"""Windows 当前用户的交互式登录任务和旧 Run 项迁移。"""

import os
import subprocess
import sys
import tempfile
import winreg
from pathlib import Path

import pywintypes
import win32api
import win32con
import win32crypt
import win32security
from win32com.client.dynamic import Dispatch

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP = "FinoraSync"
LOGON_TRIGGER = 9
EXEC_ACTION = 0
INTERACTIVE = 3
LIMITED = 0
IGNORE_NEW = 2
VALIDATE_ONLY = 1
CREATE_OR_UPDATE = 6
NOT_FOUND = -2147024894


def definition(path, exe):
    """为指定绝对路径和当前用户构建任务，返回文件夹、任务名、定义和 SID。"""
    token = win32security.OpenProcessToken(
        win32api.GetCurrentProcess(), win32con.TOKEN_QUERY
    )
    sid = win32security.ConvertSidToStringSid(
        win32security.GetTokenInformation(token, win32security.TokenUser)[0]
    )
    service = Dispatch("Schedule.Service")
    service.Connect()
    task = service.NewTask(0)
    task.RegistrationInfo.Description = "FinoraSync local ledger"
    task.Principal.UserId = sid
    task.Principal.LogonType = INTERACTIVE
    task.Principal.RunLevel = LIMITED
    trigger = task.Triggers.Create(LOGON_TRIGGER)
    trigger.UserId = sid
    trigger.Delay = "PT45S"
    settings = task.Settings
    settings.MultipleInstances = IGNORE_NEW
    settings.RestartInterval = "PT1M"
    settings.RestartCount = 3
    settings.ExecutionTimeLimit = "PT0S"
    settings.StartWhenAvailable = True
    settings.DisallowStartIfOnBatteries = False
    settings.StopIfGoingOnBatteries = False
    action = task.Actions.Create(EXEC_ACTION)
    action.Path = str(exe)
    action.Arguments = subprocess.list2cmdline(
        ["run", "--vault", str(path), "--background"]
    )
    action.WorkingDirectory = str(exe.parent)
    return service.GetFolder("\\"), APP + "-" + sid, task, sid


def validate(path, exe):
    """调用系统任务计划程序只校验 XML，不创建或更新任务。"""
    folder, name, task, sid = definition(path, exe)
    folder.RegisterTask(name, task.XmlText, VALIDATE_ONLY, sid, None, INTERACTIVE)
    return task.XmlText


def existing(folder, name, path):
    """只接受 Finora 为同一本账创建的任务，拒绝覆盖其他配置。"""
    try:
        task = folder.GetTask(name).Definition
    except pywintypes.com_error as error:
        if error.hresult == NOT_FOUND or (
            error.excepinfo and error.excepinfo[-1] == NOT_FOUND
        ):
            return None
        raise
    if (
        task.RegistrationInfo.Description != "FinoraSync local ledger"
        or task.Actions.Count != 1
    ):
        raise ValueError("任务名称冲突")
    action = task.Actions.Item(1)
    expected = subprocess.list2cmdline(["run", "--vault", str(path), "--background"])
    if (
        Path(action.Path).name.lower() != "finorasync.exe"
        or action.Arguments != expected
    ):
        raise ValueError("已有任务与目标不符")
    return task


def legacy(path, remove=False):
    """只清理命令行完全符合旧版约定且指向同一账本的 Run 值。"""
    access = winreg.KEY_QUERY_VALUE | (winreg.KEY_SET_VALUE if remove else 0)
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, access) as reg:
            value, kind = winreg.QueryValueEx(reg, APP)
            suffix = " " + subprocess.list2cmdline(
                ["run", "--vault", str(path), "--background"]
            )
            target = Path(value.removesuffix(suffix).strip('"'))
            if (
                kind != winreg.REG_SZ
                or not target.is_absolute()
                or target.name.lower() != "finorasync.exe"
                or value != subprocess.list2cmdline([str(target)]) + suffix
            ):
                raise ValueError("旧启动项不匹配")
            if remove:
                winreg.DeleteValue(reg, APP)
    except FileNotFoundError:
        return


def startup(path, password, enable):
    """显式配置计划任务。新任务登记前保留旧入口，写入失败不暴露口令。"""
    if not getattr(sys, "frozen", False):
        raise ValueError("请使用打包的 FinoraSync.exe")
    secret = path.with_name(path.name + ".dpapi")
    folder, name, task, sid = definition(path, Path(sys.executable))
    old = existing(folder, name, path)
    legacy(path)
    if not enable:
        if old is not None:
            folder.DeleteTask(name, 0)
        legacy(path, True)
        secret.unlink(missing_ok=True)
        return
    wrapped = win32crypt.CryptProtectData(
        password.encode(), "Finora", str(path).encode(), None, None, 1
    )
    # 先验证系统接受该任务，再写入 DPAPI 文件。登记失败时恢复原凭据。
    folder.RegisterTask(name, task.XmlText, VALIDATE_ONLY, sid, None, INTERACTIVE)
    previous = secret.read_bytes() if secret.exists() else None
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(wrapped)
    try:
        os.replace(f.name, secret)
    finally:
        Path(f.name).unlink(missing_ok=True)
    registered = False
    try:
        folder.RegisterTaskDefinition(
            name, task, CREATE_OR_UPDATE, sid, None, INTERACTIVE
        )
        registered = True
        if existing(folder, name, path) is None:
            raise RuntimeError("任务未登记")
        legacy(path, True)
    except Exception:
        if registered:
            if old is None:
                folder.DeleteTask(name, 0)
            else:
                folder.RegisterTaskDefinition(
                    name, old, CREATE_OR_UPDATE, sid, None, INTERACTIVE
                )
        if previous is None:
            secret.unlink(missing_ok=True)
        else:
            secret.write_bytes(previous)
        raise
