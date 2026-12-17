package main

import (
	"errors"
	"fmt"
	"os/exec"
	"runtime"
	"strings"
)

var (
	ErrPickerCanceled    = errors.New("file picker canceled")
	ErrPickerUnavailable = errors.New("native file picker unavailable")
)

func pickLocalPath(kind string) (string, error) {
	normalized := strings.ToLower(strings.TrimSpace(kind))
	if normalized != "folder" && normalized != "zip" {
		return "", fmt.Errorf("invalid picker kind: %q", kind)
	}

	switch runtime.GOOS {
	case "windows":
		return pickLocalPathWindows(normalized)
	case "darwin":
		return pickLocalPathDarwin(normalized)
	default:
		return pickLocalPathLinux(normalized)
	}
}

func pickLocalPathWindows(kind string) (string, error) {
	// Hidden topmost owner ensures the native dialog appears in front of the browser window.
	var script string
	if kind == "folder" {
		script = strings.Join([]string{
			"Add-Type -TypeDefinition @'",
			"using System;",
			"using System.Runtime.InteropServices;",
			"public static class ModernFolderPicker {",
			"  [ComImport, Guid(\"DC1C5A9C-E88A-4dde-A5A1-60F82A20AEF7\")]",
			"  private class FileOpenDialog {}",
			"  [ComImport, Guid(\"d57c7288-d4ad-4768-be02-9d969532d960\"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]",
			"  private interface IFileOpenDialog {",
			"    [PreserveSig] int Show(IntPtr parent);",
			"    void SetFileTypes(uint cFileTypes, IntPtr rgFilterSpec);",
			"    void SetFileTypeIndex(uint iFileType);",
			"    void GetFileTypeIndex(out uint piFileType);",
			"    void Advise(IntPtr pfde, out uint pdwCookie);",
			"    void Unadvise(uint dwCookie);",
			"    void SetOptions(uint fos);",
			"    void GetOptions(out uint pfos);",
			"    void SetDefaultFolder(IShellItem psi);",
			"    void SetFolder(IShellItem psi);",
			"    void GetFolder(out IShellItem ppsi);",
			"    void GetCurrentSelection(out IShellItem ppsi);",
			"    void SetFileName([MarshalAs(UnmanagedType.LPWStr)] string pszName);",
			"    void GetFileName([MarshalAs(UnmanagedType.LPWStr)] out string pszName);",
			"    void SetTitle([MarshalAs(UnmanagedType.LPWStr)] string pszTitle);",
			"    void SetOkButtonLabel([MarshalAs(UnmanagedType.LPWStr)] string pszText);",
			"    void SetFileNameLabel([MarshalAs(UnmanagedType.LPWStr)] string pszLabel);",
			"    void GetResult(out IShellItem ppsi);",
			"  }",
			"  [ComImport, Guid(\"43826d1e-e718-42ee-bc55-a1e261c37bfe\"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]",
			"  private interface IShellItem {",
			"    void BindToHandler(IntPtr pbc, ref Guid bhid, ref Guid riid, out IntPtr ppv);",
			"    void GetParent(out IShellItem ppsi);",
			"    void GetDisplayName(uint sigdnName, [MarshalAs(UnmanagedType.LPWStr)] out string ppszName);",
			"  }",
			"  public static string Pick(string title) {",
			"    var dlg = (IFileOpenDialog)new FileOpenDialog();",
			"    uint opts; dlg.GetOptions(out opts);",
			"    dlg.SetOptions(opts | 0x20u | 0x40u);",
			"    dlg.SetTitle(title);",
			"    if (dlg.Show(IntPtr.Zero) != 0) return \"\";",
			"    IShellItem item; dlg.GetResult(out item);",
			"    string path; item.GetDisplayName(0x80058000u, out path);",
			"    return path ?? \"\";",
			"  }",
			"}",
			"'@",
			"[Console]::Out.Write([ModernFolderPicker]::Pick('Select Concept Map Folder'))",
		}, "\n")
	} else {
		script = strings.Join([]string{
			"Add-Type -AssemblyName System.Windows.Forms",
			"$owner = New-Object System.Windows.Forms.Form",
			"$owner.TopMost = $true",
			"$owner.ShowInTaskbar = $false",
			"$owner.WindowState = [System.Windows.Forms.FormWindowState]::Minimized",
			"$dlg = New-Object System.Windows.Forms.OpenFileDialog",
			"$dlg.Title = 'Select Concept Map .zip'",
			"$dlg.Filter = 'Concept Map Zip (*.zip)|*.zip'",
			"if ($dlg.ShowDialog($owner) -eq [System.Windows.Forms.DialogResult]::OK) { [Console]::Out.Write($dlg.FileName) }",
			"$dlg.Dispose()",
			"$owner.Dispose()",
		}, "; ")
	}

	cmd := exec.Command("powershell.exe", "-NoProfile", "-NonInteractive", "-STA", "-Command", script)
	out, err := cmd.Output()
	if err != nil {
		return "", ErrPickerUnavailable
	}
	selected := strings.TrimSpace(string(out))
	if selected == "" {
		return "", ErrPickerCanceled
	}
	return selected, nil
}

func pickLocalPathDarwin(kind string) (string, error) {
	var script string
	if kind == "folder" {
		script = `POSIX path of (choose folder with prompt "Select Concept Map Folder")`
	} else {
		script = `POSIX path of (choose file with prompt "Select Concept Map .zip" of type {"zip"})`
	}

	cmd := exec.Command("osascript", "-e", script)
	out, err := cmd.CombinedOutput()
	if err != nil {
		msg := string(out)
		if strings.Contains(msg, "-128") || strings.Contains(msg, "User canceled") {
			return "", ErrPickerCanceled
		}
		return "", ErrPickerUnavailable
	}
	selected := strings.TrimSpace(string(out))
	if selected == "" {
		return "", ErrPickerCanceled
	}
	return selected, nil
}

func pickLocalPathLinux(kind string) (string, error) {
	if _, err := exec.LookPath("zenity"); err == nil {
		args := []string{"--file-selection"}
		if kind == "folder" {
			args = append(args, "--directory", "--title=Select Concept Map Folder")
		} else {
			args = append(args, "--title=Select Concept Map .zip", "--file-filter=*.zip")
		}
		out, runErr := exec.Command("zenity", args...).Output()
		if runErr != nil {
			var exitErr *exec.ExitError
			if errors.As(runErr, &exitErr) && exitErr.ExitCode() == 1 {
				return "", ErrPickerCanceled
			}
			return "", ErrPickerUnavailable
		}
		selected := strings.TrimSpace(string(out))
		if selected == "" {
			return "", ErrPickerCanceled
		}
		return selected, nil
	}

	if _, err := exec.LookPath("kdialog"); err == nil {
		var args []string
		if kind == "folder" {
			args = []string{"--getexistingdirectory", "."}
		} else {
			args = []string{"--getopenfilename", ".", "*.zip|Concept Map Zip (*.zip)"}
		}
		out, runErr := exec.Command("kdialog", args...).Output()
		if runErr != nil {
			var exitErr *exec.ExitError
			if errors.As(runErr, &exitErr) && exitErr.ExitCode() == 1 {
				return "", ErrPickerCanceled
			}
			return "", ErrPickerUnavailable
		}
		selected := strings.TrimSpace(string(out))
		if selected == "" {
			return "", ErrPickerCanceled
		}
		return selected, nil
	}

	return "", ErrPickerUnavailable
}
