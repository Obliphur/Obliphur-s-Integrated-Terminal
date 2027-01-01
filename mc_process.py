"""只监管本次挂起创建的进程树；没有 Job 时拒绝启动。"""
import hashlib
import json
import os
import subprocess
import threading


class Lease:
    def __init__(self, root):
        import win32api, win32event
        key = hashlib.sha256(os.fsencode(os.path.normcase(os.path.realpath(root)))).hexdigest()
        self.handle = win32event.CreateMutex(None, False, 'Local\\OIT.MC.' + key)
        if win32api.GetLastError() == 183:
            self.close()
            raise RuntimeError('已有受管实例')

    def close(self):
        if self.handle:
            self.handle.Close()
            self.handle = None


class Child:
    def __init__(self, args, cwd, initial):
        import _winapi as w, msvcrt, win32job as jobs, win32api, win32process
        packet = json.dumps(initial, separators=(',', ':')).encode('ascii') + b'\n'
        if len(packet) > 32768:
            raise ValueError('启动数据过长')
        self.job = self.process = None
        self.pid = None
        rd, wr = os.pipe()
        handles = []
        thread = None
        try:
            # pywin32 的部分版本不接受 None 名称；用原生 API 创建不可继承的匿名 Job。
            import ctypes
            import pywintypes
            create = ctypes.WinDLL('kernel32', use_last_error=True).CreateJobObjectW
            create.argtypes = (ctypes.c_void_p, ctypes.c_wchar_p)
            create.restype = ctypes.c_void_p
            raw = create(None, None)
            if not raw:
                raise ctypes.WinError(ctypes.get_last_error())
            self.job = pywintypes.HANDLE(raw)
            info = jobs.QueryInformationJobObject(self.job, jobs.JobObjectExtendedLimitInformation)
            info['BasicLimitInformation']['LimitFlags'] |= jobs.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            jobs.SetInformationJobObject(self.job, jobs.JobObjectExtendedLimitInformation, info)
            si = subprocess.STARTUPINFO()
            si.dwFlags = subprocess.STARTF_USESTDHANDLES | subprocess.STARTF_USESHOWWINDOW
            si.wShowWindow = 0
            me = w.GetCurrentProcess()
            with open(os.devnull, 'wb') as null:
                for fd in (rd, null.fileno()):
                    handles.append(w.DuplicateHandle(me, msvcrt.get_osfhandle(fd), me, 0, True, w.DUPLICATE_SAME_ACCESS))
                si.hStdInput, si.hStdOutput = handles
                si.hStdError = si.hStdOutput
                si.lpAttributeList = {'handle_list': handles}
                # 不继承 JVM 选项、动态类路径、代理令牌或其他应用变量。
                env = {k: v for k, v in os.environ.items() if k.upper() in {
                    'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'USERPROFILE', 'APPDATA', 'LOCALAPPDATA',
                    'PROGRAMDATA', 'PROCESSOR_ARCHITECTURE', 'NUMBER_OF_PROCESSORS', 'SYSTEMDRIVE'}}
                env['PATH'] = os.path.join(env['SYSTEMROOT'], 'System32')
                self.process, thread, self.pid, _ = w.CreateProcess(
                    args[0], subprocess.list2cmdline(args), None, None, True,
                    subprocess.CREATE_NO_WINDOW | 4, env, str(cwd), si)
            try:
                jobs.AssignProcessToJobObject(self.job, self.process)
                if not jobs.IsProcessInJob(self.process, self.job):
                    raise OSError('监管失败')
                if win32process.ResumeThread(thread) != 1:
                    raise OSError('恢复失败')
            except BaseException:
                w.TerminateProcess(self.process, 1)
                raise
            def feed(fd):
                try:
                    with os.fdopen(fd, 'wb') as out:
                        out.write(packet)
                except OSError:
                    pass
            threading.Thread(target=feed, args=(wr,), daemon=True).start()
            wr = None
        except BaseException:
            self.close()
            raise
        finally:
            for h in handles + [thread]:
                if h is not None:
                    w.CloseHandle(h)
            os.close(rd)
            if wr is not None:
                os.close(wr)

    def wait(self, seconds):
        import _winapi as w
        return w.WaitForSingleObject(self.process, max(0, int(seconds*1000))) == 0

    def clean_exit(self, seconds):
        import _winapi as w
        return self.wait(seconds) and w.GetExitCodeProcess(self.process) == 0

    def close(self):
        import _winapi as w
        if self.job is not None:
            self.job.Close()
            self.job = None
        if self.process is not None:
            self.wait(2)
            w.CloseHandle(self.process)
            self.process = None
