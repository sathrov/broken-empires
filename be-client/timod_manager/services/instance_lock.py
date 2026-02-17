"""Single instance lock using Windows named mutex.

Prevents multiple instances of BrokenEmpires.exe from running simultaneously.
The Windows kernel automatically releases the mutex when the owning process
terminates (normal exit or crash), so no stale-lock cleanup is needed.

Uses ctypes + kernel32.CreateMutexW (stdlib only, no external deps).
"""

import ctypes
import ctypes.wintypes
import sys
import tkinter as tk
from tkinter import messagebox

# Mutex name - unique to TiMod Connector
_MUTEX_NAME = "TiModConnector_SingleInstance"

# Win32 error code returned when a mutex with the same name already exists
_ERROR_ALREADY_EXISTS = 183

# Module-level handle to prevent garbage collection (closing the mutex)
_mutex_handle: ctypes.wintypes.HANDLE | None = None


def acquire_instance_lock() -> bool:
    """Attempt to acquire the single-instance mutex.

    Returns:
        True if the lock was acquired (this is the first instance).
        False if another instance already holds the lock.
    """
    global _mutex_handle

    # CreateMutexW(lpMutexAttributes, bInitialOwner, lpName)
    # bInitialOwner=False: we don't need ownership, just existence check
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.CreateMutexW(None, False, _MUTEX_NAME)

    if handle == 0:
        # CreateMutexW failed entirely (unexpected) - allow app to run
        return True

    last_error = kernel32.GetLastError()

    if last_error == _ERROR_ALREADY_EXISTS:
        # Another instance already created this mutex
        kernel32.CloseHandle(handle)
        return False

    # Lock acquired successfully - store handle to keep mutex alive
    _mutex_handle = handle
    return True


def show_already_running_message() -> None:
    """Display a warning dialog telling the user another instance is running."""
    # Create a temporary hidden root window for the messagebox
    root = tk.Tk()
    root.withdraw()

    messagebox.showwarning(
        "TiMod Connector",
        "TiMod Connector is already running.\n\n"
        "Please close the existing instance first.",
    )

    root.destroy()
