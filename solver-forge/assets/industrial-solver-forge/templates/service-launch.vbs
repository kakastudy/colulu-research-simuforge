' Hidden launcher for Windows: start an external system with NO visible window, and
' hand the real pid back to the host.
'
' WHY THIS EXISTS
'   Spawning `cmd /c ...` directly lets the Windows 11 "default terminal" adopt the
'   child console as a VISIBLE window (measured: class CASCADIA_HOSTING_WINDOW_CLASS,
'   1199x616, titled with the command line). `windowsHide` (CREATE_NO_WINDOW) only
'   suppresses the immediate child, not that adoption; `detached`
'   (DETACHED_PROCESS) is worse — cmd.exe gets no inheritable console and calls
'   AllocConsole(), which pops a window again.
'
'   wscript.exe is a GUI-subsystem program, so it needs no console at all. Creating
'   the process through Win32_Process.Create with ShowWindow=0 means the console is
'   hidden from the moment it exists and cannot be adopted. It also returns the real
'   pid (WMI [out] parameter), which is what makes `taskkill /T` able to reap the
'   whole tree.
'
' USAGE
'   wscript.exe //B //Nologo service-launch.vbs "<work dir>" "<wrapper.cmd>" "<pid file>"
'
'   pid file content: rc=<WMI return> pid=<process id> err=<script error> cmd=<command line>
'   One line that answers "what actually ran" — the host surfaces it when startup fails.
'
' TWO MEASURED TRAPS
'   1. The command line must not contain nested quotes when it goes through WMI
'      (`cmd /c ""x.cmd""` makes Create return an empty value and the service dies
'      silently).
'   2. The 8.3 short path contains no spaces, so no quotes are needed at all; on a
'      volume with 8.3 disabled we fall back to the quoted form and the `cmd=` field
'      keeps the truth.
'
' Adapted from the SimuForge workbench launcher (dsh-simuforge/lib/service-launch.vbs),
' which is the implementation that fixed the boiler decision-support system's black
' window on 2026-11-27. Kept verbatim in shape on purpose: this file has already cost
' somebody a day.
Option Explicit
Dim fso, args, workDir, target, pidFile, pid, rc, startup, svc, shortPath, cmdLine, errAt
Set fso = CreateObject("Scripting.FileSystemObject")
Set args = WScript.Arguments
If args.Count < 3 Then
  WScript.Echo "usage: wscript.exe //B //Nologo service-launch.vbs ""<work dir>"" ""<wrapper.cmd>"" ""<pid file>"""
  WScript.Quit 2
End If
workDir = args(0)
target = args(1)
pidFile = args(2)
pid = 0
errAt = 0

On Error Resume Next
shortPath = fso.GetFile(target).ShortPath
If Err.Number <> 0 Or shortPath = "" Then
  errAt = Err.Number
  shortPath = target
End If
If InStr(shortPath, " ") > 0 Then
  cmdLine = "cmd /d /s /c " & Chr(34) & shortPath & Chr(34)
Else
  cmdLine = "cmd /d /s /c " & shortPath
End If

Set startup = GetObject("winmgmts:root\cimv2:Win32_ProcessStartup").SpawnInstance_
startup.ShowWindow = 0
Set svc = GetObject("winmgmts:root\cimv2:Win32_Process")
Err.Clear
rc = svc.Create(cmdLine, workDir, startup, pid)
If Err.Number <> 0 Then
  fso.CreateTextFile(pidFile, True).WriteLine "rc=" & rc & " pid=" & pid & " err=" & Err.Number & " " & Err.Description & " cmd=" & cmdLine
Else
  fso.CreateTextFile(pidFile, True).WriteLine "rc=" & rc & " pid=" & pid & " err=" & errAt & " cmd=" & cmdLine
End If
On Error GoTo 0
