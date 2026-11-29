"""Run the battle stats watcher only while a modded WoWs client is running."""
import argparse
import ctypes
from ctypes import wintypes as w
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import subprocess
import sys
import time


GAME_EXES = {'worldofwarships64.exe', 'worldofwarships.exe'}
SCRIPT_DIR = Path(__file__).resolve().parent
MUTEX_NAME = r'Local\DownBadBattleStats.Daemon'  # Also excludes the previous daemon.
STOP_EVENT_NAME = MUTEX_NAME + '.Stop'
SCAN_MS = 4000
RETRY_MAX_MS = 30000
WAIT_TIMEOUT = 258
LOG = logging.getLogger('companion')


class ProcessEntry(ctypes.Structure):
    _fields_ = [
        ('size', w.DWORD), ('usage', w.DWORD), ('pid', w.DWORD),
        ('heap_id', ctypes.c_size_t), ('module_id', w.DWORD), ('threads', w.DWORD),
        ('parent_pid', w.DWORD), ('priority', w.LONG), ('flags', w.DWORD),
        ('exe', w.WCHAR * 260),
    ]


class JobBasicLimits(ctypes.Structure):
    _fields_ = [
        ('process_time', ctypes.c_int64), ('job_time', ctypes.c_int64),
        ('flags', w.DWORD), ('min_working_set', ctypes.c_size_t),
        ('max_working_set', ctypes.c_size_t), ('process_limit', w.DWORD),
        ('affinity', ctypes.c_size_t), ('priority', w.DWORD), ('scheduling', w.DWORD),
    ]


class JobExtendedLimits(ctypes.Structure):
    _fields_ = [
        ('basic', JobBasicLimits), ('io_counters', ctypes.c_uint64 * 6),
        ('process_memory', ctypes.c_size_t), ('job_memory', ctypes.c_size_t),
        ('peak_process_memory', ctypes.c_size_t), ('peak_job_memory', ctypes.c_size_t),
    ]


# use_last_error preserves the calling thread's error code across ctypes calls.
kernel = ctypes.WinDLL('kernel32', use_last_error=True)


def bind(name, result, *arguments):
    function = getattr(kernel, name)
    function.restype = result
    function.argtypes = arguments
    return function


create_mutex = bind('CreateMutexW', w.HANDLE, w.LPVOID, w.BOOL, w.LPCWSTR)
open_mutex = bind('OpenMutexW', w.HANDLE, w.DWORD, w.BOOL, w.LPCWSTR)
release_mutex = bind('ReleaseMutex', w.BOOL, w.HANDLE)
create_event = bind('CreateEventW', w.HANDLE, w.LPVOID, w.BOOL, w.BOOL, w.LPCWSTR)
open_event = bind('OpenEventW', w.HANDLE, w.DWORD, w.BOOL, w.LPCWSTR)
set_event = bind('SetEvent', w.BOOL, w.HANDLE)
create_snapshot = bind('CreateToolhelp32Snapshot', w.HANDLE, w.DWORD, w.DWORD)
process_first = bind('Process32FirstW', w.BOOL, w.HANDLE, ctypes.POINTER(ProcessEntry))
process_next = bind('Process32NextW', w.BOOL, w.HANDLE, ctypes.POINTER(ProcessEntry))
open_process = bind('OpenProcess', w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
query_image = bind('QueryFullProcessImageNameW', w.BOOL, w.HANDLE, w.DWORD,
                   w.LPWSTR, ctypes.POINTER(w.DWORD))
close_handle = bind('CloseHandle', w.BOOL, w.HANDLE)
wait_one = bind('WaitForSingleObject', w.DWORD, w.HANDLE, w.DWORD)
wait_many = bind('WaitForMultipleObjects', w.DWORD, w.DWORD, ctypes.POINTER(w.HANDLE),
                 w.BOOL, w.DWORD)
create_job = bind('CreateJobObjectW', w.HANDLE, w.LPVOID, w.LPCWSTR)
set_job_info = bind('SetInformationJobObject', w.BOOL, w.HANDLE, ctypes.c_int,
                    w.LPVOID, w.DWORD)
assign_job = bind('AssignProcessToJobObject', w.BOOL, w.HANDLE, w.HANDLE)
current_process = bind('GetCurrentProcess', w.HANDLE)


def win_error():
    return ctypes.WinError(ctypes.get_last_error())


def log_error(action, error):
    # Exception messages and tracebacks can contain local paths or input data.
    LOG.error('%s (%s, code=%s).', action, type(error).__name__,
              getattr(error, 'winerror', None) or getattr(error, 'errno', None))


def request_stop():
    mutex = open_mutex(0x100001, False, MUTEX_NAME)  # SYNCHRONIZE | MUTEX_MODIFY_STATE
    if not mutex:
        return 2 if ctypes.get_last_error() == 2 else 1
    try:
        # A newly launched daemon may still be creating the endpoint.
        for _ in range(10):
            event = open_event(0x0002, False, STOP_EVENT_NAME)  # EVENT_MODIFY_STATE
            if event:
                try:
                    if not set_event(event):
                        return 1
                finally:
                    close_handle(event)
                result = wait_one(mutex, 10000)
                if result in (0, 128):  # Acquired or abandoned mutex.
                    release_mutex(mutex)
                    return 0
                return 1
            if ctypes.get_last_error() != 2:
                return 1
            time.sleep(0.1)
        return 2  # No stop endpoint (including the legacy daemon).
    finally:
        close_handle(mutex)


def contain_watcher():
    job = create_job(None, None)
    if not job:
        raise win_error()
    limits = JobExtendedLimits()
    limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if (not set_job_info(job, 9, ctypes.byref(limits), ctypes.sizeof(limits))
            or not assign_job(job, current_process())):
        error = win_error()
        close_handle(job)
        raise error
    # Keep the non-inheritable handle open until process exit so a crash also
    # stops the watcher. Closing it explicitly would kill this process too.


def game_process_ids():
    snapshot = create_snapshot(2, 0)  # TH32CS_SNAPPROCESS
    if snapshot == ctypes.c_void_p(-1).value:
        raise win_error()
    try:
        pids = []
        entry = ProcessEntry()
        entry.size = ctypes.sizeof(entry)
        found = process_first(snapshot, ctypes.byref(entry))
        while found:
            if entry.exe.casefold() in GAME_EXES:
                pids.append(entry.pid)
            found = process_next(snapshot, ctypes.byref(entry))
        if ctypes.get_last_error() != 18:  # ERROR_NO_MORE_FILES
            raise win_error()
        return pids
    finally:
        close_handle(snapshot)


def game_build(image):
    if image.name.casefold() not in GAME_EXES:
        return None
    directory = image.parent
    if directory.name.casefold() in ('bin64', 'bin32'):
        directory = directory.parent
    if (directory.parent.name.casefold() == 'bin'
            and directory.name.isascii() and directory.name.isdecimal()):
        return directory.parent.parent, directory.name
    return None


def find_game(configured_dir):
    for pid in game_process_ids():
        handle = open_process(0x101000, False, pid)  # SYNCHRONIZE | QUERY_LIMITED_INFORMATION
        if not handle:
            continue
        keep_handle = False
        try:
            image = ctypes.create_unicode_buffer(32768)
            size = w.DWORD(len(image))
            if not query_image(handle, 0, image, ctypes.byref(size)):
                continue
            location = game_build(Path(image.value))
            if location and (configured_dir is None or location[0] == configured_dir):
                result = wait_one(handle, 0)
                if result == WAIT_TIMEOUT:
                    keep_handle = True
                    yield handle, pid, *location
                elif result != 0:
                    raise win_error()
        finally:
            # The caller releases each yielded process handle.
            if not keep_handle:
                close_handle(handle)


def watcher_command(root, build, region):
    mod = root / 'bin' / build / 'res_mods' / 'PnFMods' / 'DownBadBattleStats'
    replays = root / 'replays'
    if not (mod / 'Main.py').is_file() or not replays.is_dir():
        return None
    command = [sys.executable, '-B', str(SCRIPT_DIR / 'battle_stats.py'), str(replays),
               '--output', str(mod / 'downbad-battle-stats.xml'), '--region', region,
               '--watch', '--game-log', str(root / 'profile' / 'python.log')]
    if (SCRIPT_DIR / 'application-id.local').is_file() or os.getenv('WOWS_APPLICATION_ID'):
        command.append('--query')
    return command


def wait_for_game_or_stop(stop, game, timeout):
    handles = (w.HANDLE * 2)(stop, game)
    result = wait_many(len(handles), handles, False, timeout)
    if result in (0, 1, WAIT_TIMEOUT):
        return result
    raise win_error()


def follow_game(stop, game, root, build, region, command):
    delay = SCAN_MS
    while wait_for_game_or_stop(stop, game, 0) == WAIT_TIMEOUT:
        if command:
            child = None
            try:
                child = subprocess.Popen(command, creationflags=subprocess.CREATE_NO_WINDOW,
                                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL, cwd=SCRIPT_DIR)
                LOG.info('Started watcher (PID %d).', child.pid)
                started = time.monotonic()
                while wait_for_game_or_stop(stop, game, 1000) == WAIT_TIMEOUT:
                    status = child.poll()
                    if status is not None:
                        if time.monotonic() - started >= 30:
                            delay = SCAN_MS
                        LOG.warning('Watcher exited (code %d). Retrying in %g seconds.',
                                    status, delay / 1000)
                        break
                else:
                    return
            except OSError as error:
                log_error('Could not start or monitor watcher', error)
            finally:
                if child is not None and child.poll() is None:
                    child.terminate()
                    child.wait()
                    LOG.info('Stopped watcher (PID %d).', child.pid)

        if wait_for_game_or_stop(stop, game, delay) != WAIT_TIMEOUT:
            return
        delay = min(delay * 2, RETRY_MAX_MS)
        command = watcher_command(root, build, region)


def monitor(stop, args):
    configured_dir = args.game_dir or os.getenv('WOWS_GAME_DIR')
    if configured_dir:
        configured_dir = Path(configured_dir).resolve()
    reported_game = None
    scan_failed = False
    while wait_one(stop, 0) == WAIT_TIMEOUT:
        seen_game = None
        try:
            for handle, pid, root, build in find_game(configured_dir):
                try:
                    if seen_game is None:
                        seen_game = (pid, build)
                        if seen_game != reported_game:
                            LOG.info('Detected game (PID %d, Build %s).', pid, build)
                    command = watcher_command(root, build, args.region)
                    if command:
                        if args.once:
                            LOG.info('One-shot scan found an installed mod (Build %s).', build)
                            return 0
                        if (pid, build) != seen_game:
                            LOG.info('Detected game with installed mod (PID %d, Build %s).', pid, build)
                        scan_failed = False
                        follow_game(stop, handle, root, build, args.region, command)
                        if wait_one(handle, 0) == 0:
                            LOG.info('Game exited (PID %d).', pid)
                        reported_game = None
                        break
                finally:
                    close_handle(handle)
            else:
                if seen_game is not None and seen_game != reported_game:
                    LOG.info('Waiting for the installed mod and replay directory.')
                elif seen_game is None and (args.once or reported_game is not None):
                    LOG.info('No supported game process detected.')
                reported_game = seen_game
                scan_failed = False
                if args.once:
                    return 0
                if wait_one(stop, SCAN_MS) != WAIT_TIMEOUT:
                    return 0
        except OSError as error:
            if not scan_failed:
                log_error('Could not detect or monitor the game', error)
                scan_failed = True
            if args.once:
                return 1
            if wait_one(stop, SCAN_MS) != WAIT_TIMEOUT:
                return 0
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--region', choices=('asia', 'eu', 'na'), default='asia')
    parser.add_argument('--game-dir', type=Path, help='Limit detection to this installation')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--once', action='store_true', help='Scan once without starting a watcher')
    mode.add_argument('--stop', action='store_true', help='Signal and wait for the running daemon')
    args = parser.parse_args()
    if args.stop:
        return request_stop()

    ctypes.set_last_error(0)
    mutex = create_mutex(None, True, MUTEX_NAME)
    if not mutex:
        return 1
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        close_handle(mutex)
        return 0

    stop = None
    handler = None
    try:
        stop = create_event(None, True, False, STOP_EVENT_NAME)
        if not stop:
            raise win_error()
        handler = RotatingFileHandler(SCRIPT_DIR / 'companion-daemon.log',
                                      maxBytes=256 * 1024, backupCount=1, encoding='utf-8')
        handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
        LOG.addHandler(handler)
        LOG.setLevel(logging.INFO)
        logging.raiseExceptions = False
        LOG.info('Daemon started (PID %d, region %s).', os.getpid(), args.region)
        if not args.once:
            contain_watcher()
        return monitor(stop, args)
    except OSError as error:
        if handler is not None:
            log_error('Daemon failed', error)
        return 1
    finally:
        if stop:
            close_handle(stop)
        if handler is not None:
            LOG.info('Daemon stopped.')
            LOG.removeHandler(handler)
            handler.close()
        release_mutex(mutex)
        close_handle(mutex)


if __name__ == '__main__':
    sys.exit(main())
