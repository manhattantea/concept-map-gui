package main

import (
	"errors"
	"os/exec"
	"runtime"
	"strings"
)

// <~>
// Opens a native OS folder or .zip file picker on the local machine so the Go
// server can read concept maps directly from disk without browser file uploads.
// Called by handleOpenLocal in cmd/studio/main.go.
// <~>

var (
	ErrPickerCanceled    = errors.New("file picker canceled")
	ErrPickerUnavailable = errors.New("native file picker unavailable")
)

// <~>
// Dispatches to the host OS native dialog (Windows PowerShell WinForms, macOS
// osascript, or Linux zenity/kdialog) and returns the selected local filesystem path.
// <~>
func pickLocalPath(kind string) (string, error) {
	// normalize kind to lowercase ("folder" or "zip")
	// if kind is not "folder" and not "zip"
		// return empty string and invalid kind error

	// dispatch by runtime.GOOS
	// if Windows
		// run pickLocalPathWindows(kind)
	// if macOS (darwin)
		// run pickLocalPathDarwin(kind)
	// otherwise (Linux / Unix)
		// run pickLocalPathLinux(kind)
}

func pickLocalPathWindows(kind string) (string, error) {
	// build single-threaded apartment PowerShell script using System.Windows.Forms
	// create hidden topmost Form owner so the native dialog appears in front of the browser window
	// if kind is "folder"
		// configure FolderBrowserDialog with description "Select Concept Map Folder" and UseDescriptionForTitle enabled
		// show dialog with topmost owner; print SelectedPath to stdout if result is OK
	// else (kind is "zip")
		// configure OpenFileDialog with title "Select Concept Map .zip" and filter "Concept Map Zip (*.zip)|*.zip"
		// show dialog with topmost owner; print FileName to stdout if result is OK

	// execute powershell.exe with -NoProfile -NonInteractive -STA -Command <script>
	// if command execution fails (e.g., powershell unavailable)
		// return empty string and ErrPickerUnavailable
	// trim whitespace from stdout; if empty
		// return empty string and ErrPickerCanceled
	// return selected path and nil error
}

func pickLocalPathDarwin(kind string) (string, error) {
	// build osascript command: "choose folder" for folder or "choose file of type {\"zip\"}" for zip, converting result via POSIX path
	// execute osascript -e <script>
	// if user canceled (exit error containing -128 or "User canceled")
		// return empty string and ErrPickerCanceled
	// if osascript is missing or fails for another reason
		// return empty string and ErrPickerUnavailable
	// trim whitespace from stdout; if empty return ErrPickerCanceled
	// return selected path and nil error
}

func pickLocalPathLinux(kind string) (string, error) {
	// if zenity is on PATH
		// run zenity --file-selection (--directory for folder, or --file-filter=*.zip for zip)
		// if exit code is 1 (user canceled) return ErrPickerCanceled
		// trim stdout and return path
	// if kdialog is on PATH
		// run kdialog --getexistingdirectory for folder or --getopenfilename for *.zip
		// if exit code is 1 (user canceled) return ErrPickerCanceled
		// trim stdout and return path
	// return empty string and ErrPickerUnavailable
}
