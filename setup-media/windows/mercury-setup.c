/* Mercury Setup for Windows.
 * Install: writes Mercury Setup to another drive in this PC (never the one Windows runs or starts from), adds a
 * one-time boot entry (BootOrder is left exactly as it was; BootNext makes the next start, and only that one,
 * run Mercury Setup), and restarts. Mercury Setup then installs on that drive and you finish on Mercury.
 * Make a USB: writes the same image to a USB drive.
 * Safety: drives holding Windows, the partition Windows starts from, or the image being written are refused;
 * you type ERASE; the drive is re-checked right before writing; everything written is read back and compared.
 * Built with mingw-w64; runs as administrator (manifest). */
#ifndef UNICODE
#define UNICODE
#endif
#define _UNICODE
#define WIN32_LEAN_AND_MEAN
#define _WIN32_WINNT 0x0602
#include <windows.h>
#include <commctrl.h>
#include <commdlg.h>
#include <winioctl.h>
#include <shellapi.h>
#include <virtdisk.h>
#include <winhttp.h>
#include <bcrypt.h>
#include <stdio.h>
#include <wchar.h>
#include "loadopt.h"
#define BLOCK (1024 * 1024)
#define MIN_INSTALL 20000000000ULL
enum { ID_INSTALL = 101, ID_USB, ID_ISO, ID_BROWSE, ID_DOWNLOAD, ID_DRIVE, ID_REFRESH, ID_CONFIRM, ID_BACK, ID_GO, ID_PROG, ID_RESTART, ID_LATER };
#define WM_PROG (WM_APP + 1)
#define WM_DONE (WM_APP + 2)
#define WM_DLPROG (WM_APP + 3)
#define WM_DLDONE (WM_APP + 4)
static const wchar_t *GV = L"{8BE4DF61-93CA-11D2-AA0D-00E098032B8C}", *MV = L"{6d657263-7572-7931-7472-6964656e7401}";
struct drive { int num; ULONGLONG size; wchar_t name[200]; const wchar_t *refuse; };
static struct drive drives[32]; static int ndrives, mode_install, page, uefi, secureboot; static unsigned ram_mb = 4096; static volatile int busy;
static HWND hwnd, hTitle, hSub, hIso, hDrive, hConfirm, hGo, hBack, hProg, hStatus, hNote, ctls[3][16]; static int nctl[3];
static HFONT font, bold, big; static HBRUSH bg; static wchar_t statusText[600];
static GUID winboot; static int have_winboot;
static ULONGLONG source_mask;   /* disks that hold the image being written */

static void status(const wchar_t *s) { SetWindowTextW(hStatus, s); }
static BOOL privilege(const wchar_t *name) { HANDLE t; TOKEN_PRIVILEGES p = {1}; if (!OpenProcessToken(GetCurrentProcess(), TOKEN_ADJUST_PRIVILEGES | TOKEN_QUERY, &t)) return FALSE; LookupPrivilegeValueW(NULL, name, &p.Privileges[0].Luid); p.Privileges[0].Attributes = SE_PRIVILEGE_ENABLED; BOOL ok = AdjustTokenPrivileges(t, FALSE, &p, 0, NULL, NULL) && GetLastError() == ERROR_SUCCESS; CloseHandle(t); return ok; }
static void fmt_size(ULONGLONG n, wchar_t *o, int c) { double v = (double)n; const wchar_t *u[] = {L"B", L"KB", L"MB", L"GB", L"TB"}; int i = 0; while (v >= 1000 && i < 4) { v /= 1000; i++; } swprintf(o, c, L"%.1f %ls", v, u[i]); }

/* Bitmask of the disks a volume ("\\?\Volume{...}\" or "C:\") has extents on. */
static ULONGLONG volume_disks(const wchar_t *vol) {
	wchar_t v[MAX_PATH]; wcsncpy(v, vol, MAX_PATH - 1); v[MAX_PATH - 1] = 0; size_t l = wcslen(v); if (l && v[l - 1] == L'\\') v[l - 1] = 0;
	if (wcslen(v) == 2 && v[1] == L':') { wchar_t t[8]; swprintf(t, 8, L"\\\\.\\%ls", v); wcscpy(v, t); }
	HANDLE h = CreateFileW(v, 0, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL, OPEN_EXISTING, 0, NULL); if (h == INVALID_HANDLE_VALUE) return 0;
	BYTE buf[sizeof(VOLUME_DISK_EXTENTS) + 15 * sizeof(DISK_EXTENT)]; VOLUME_DISK_EXTENTS *e = (void *)buf; DWORD n; ULONGLONG m = 0;
	if (DeviceIoControl(h, IOCTL_VOLUME_GET_VOLUME_DISK_EXTENTS, NULL, 0, buf, sizeof buf, &n, NULL)) for (DWORD i = 0; i < e->NumberOfDiskExtents && i < 16; i++) if (e->Extents[i].DiskNumber < 64) m |= 1ULL << e->Extents[i].DiskNumber;
	CloseHandle(h); return m;
}
static ULONGLONG path_disks(const wchar_t *path) { wchar_t mp[MAX_PATH], vol[MAX_PATH]; if (!GetVolumePathNameW(path, mp, MAX_PATH)) return 0; return GetVolumeNameForVolumeMountPointW(mp, vol, MAX_PATH) ? volume_disks(vol) : volume_disks(mp); }
static ULONGLONG windows_disks(void) { wchar_t w[MAX_PATH]; GetWindowsDirectoryW(w, MAX_PATH); return path_disks(w); }
/* The partition this boot of Windows came from (BootCurrent's HD() node), so that drive is never offered. */
static void find_winboot(void) {
	UINT16 cur; if (GetFirmwareEnvironmentVariableW(L"BootCurrent", GV, &cur, 2) != 2) return;
	wchar_t n[16]; swprintf(n, 16, L"Boot%04X", cur); BYTE b[4096]; DWORD len = GetFirmwareEnvironmentVariableW(n, GV, b, sizeof b); if (len < 8) return;
	UINT16 fpl = *(UINT16 *)(b + 4); BYTE *p = b + 6; while (p + 1 < b + len && *(UINT16 *)p) p += 2; p += 2; BYTE *end = p + fpl < b + len ? p + fpl : b + len;
	while (p + 4 <= end) { UINT16 l = *(UINT16 *)(p + 2); if (p[0] == 0x7f || l < 4) break; if (p[0] == 4 && p[1] == 1 && l >= 42 && p[41] == 2) { memcpy(&winboot, p + 24, 16); have_winboot = 1; return; } p += l; }
}
static int holds_winboot(HANDLE h) {
	if (!have_winboot) return 0; static BYTE buf[65536]; DWORD n; DRIVE_LAYOUT_INFORMATION_EX *d = (void *)buf;
	if (!DeviceIoControl(h, IOCTL_DISK_GET_DRIVE_LAYOUT_EX, NULL, 0, buf, sizeof buf, &n, NULL) || d->PartitionStyle != PARTITION_STYLE_GPT) return 0;
	for (DWORD i = 0; i < d->PartitionCount; i++) if (!memcmp(&d->PartitionEntry[i].Gpt.PartitionId, &winboot, 16)) return 1; return 0;
}
/* Drive letters on a disk, for the list ("D: E:"). */
static void letters_on(int disk, wchar_t *o, int cap) {
	o[0] = 0; wchar_t vol[MAX_PATH]; HANDLE f = FindFirstVolumeW(vol, MAX_PATH); if (f == INVALID_HANDLE_VALUE) return;
	do { if (!(volume_disks(vol) >> disk & 1)) continue; wchar_t names[512]; DWORD n; if (GetVolumePathNamesForVolumeNameW(vol, names, 512, &n)) for (wchar_t *s = names; *s; s += wcslen(s) + 1) if (wcslen(s) == 3 && (int)wcslen(o) + 4 < cap) { wcsncat(o, s, 2); wcscat(o, L" "); } } while (FindNextVolumeW(f, vol, MAX_PATH));
	FindVolumeClose(f);
}
static void refresh(void) {
	SendMessageW(hDrive, CB_RESETCONTENT, 0, 0); ndrives = 0; ULONGLONG win = windows_disks(); wchar_t iso[MAX_PATH]; GetWindowTextW(hIso, iso, MAX_PATH); source_mask = iso[0] ? path_disks(iso) : 0;
	for (int i = 0; i < 32 && ndrives < 32; i++) {
		wchar_t p[32]; swprintf(p, 32, L"\\\\.\\PhysicalDrive%d", i); HANDLE h = CreateFileW(p, 0, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL, OPEN_EXISTING, 0, NULL); if (h == INVALID_HANDLE_VALUE) continue;
		STORAGE_PROPERTY_QUERY q = {StorageDeviceProperty, PropertyStandardQuery}; BYTE buf[1024]; DWORD n; STORAGE_DEVICE_DESCRIPTOR *d = (void *)buf; GET_LENGTH_INFORMATION len = {0}; DISK_GEOMETRY_EX geo = {0};
		BOOL ok = DeviceIoControl(h, IOCTL_STORAGE_QUERY_PROPERTY, &q, sizeof q, buf, sizeof buf, &n, NULL), lok = DeviceIoControl(h, IOCTL_DISK_GET_LENGTH_INFO, NULL, 0, &len, sizeof len, &n, NULL);
		DeviceIoControl(h, IOCTL_DISK_GET_DRIVE_GEOMETRY_EX, NULL, 0, &geo, sizeof geo, &n, NULL); int wb = holds_winboot(h); CloseHandle(h);
		if (!ok || !lok || !len.Length.QuadPart) continue;
		int usb = d->BusType == BusTypeUsb || d->BusType == BusTypeSd || d->BusType == BusTypeMmc || d->RemovableMedia;
		if (!mode_install && !usb) continue;
		struct drive *x = &drives[ndrives]; x->num = i; x->size = len.Length.QuadPart; x->refuse = NULL;
		if (win >> i & 1) x->refuse = L"Windows is running from it";
		else if (wb) x->refuse = L"Windows starts from it";
		else if (source_mask >> i & 1) x->refuse = L"the Mercury image is stored on it";
		else if (mode_install && x->size < MIN_INSTALL) x->refuse = L"it's smaller than the 20 GB Mercury needs";
		else if (mode_install && geo.Geometry.BytesPerSector && geo.Geometry.BytesPerSector != 512) x->refuse = L"it uses 4K sectors, which Mercury Setup can't start from";
		char vend[64] = "", prod[64] = ""; if (d->VendorIdOffset) snprintf(vend, 64, "%s", (char *)buf + d->VendorIdOffset); if (d->ProductIdOffset) snprintf(prod, 64, "%s", (char *)buf + d->ProductIdOffset);
		const wchar_t *bus = d->BusType == BusTypeNvme ? L"NVMe" : d->BusType == BusTypeSata ? L"SATA" : usb ? L"USB" : L"";
		wchar_t sz[32], let[64]; fmt_size(x->size, sz, 32); letters_on(i, let, 64);
		swprintf(x->name, 200, L"%hs %hs  %ls %ls  Disk %d%ls%ls%ls%ls", vend, prod, sz, bus, i, let[0] ? L"  (" : L"", let, let[0] ? L")" : L"", x->refuse ? L"  \x2014 can't use: " : L"");
		if (x->refuse) wcsncat(x->name, x->refuse, 199 - wcslen(x->name));
		SendMessageW(hDrive, CB_ADDSTRING, 0, (LPARAM)x->name); ndrives++;
	}
	status(ndrives ? L"" : mode_install ? L"No other drives were found. Mercury needs its own drive of 20 GB or more." : L"No USB drives were found. Plug one in and press Refresh.");
}
static void update(void) {
	wchar_t c[16], iso[MAX_PATH]; GetWindowTextW(hConfirm, c, 16); GetWindowTextW(hIso, iso, MAX_PATH); int i = (int)SendMessageW(hDrive, CB_GETCURSEL, 0, 0);
	if (i >= 0 && drives[i].refuse) { swprintf(statusText, 600, L"That drive can't be used: %ls.", drives[i].refuse); status(statusText); } else if (!busy && page == 1 && i >= 0) status(L"");
	EnableWindow(hGo, !busy && i >= 0 && !drives[i].refuse && iso[0] && !wcscmp(c, L"ERASE"));
}
/* Opened from a mounted Mercury ISO: use the .iso file behind it (its full size, and its drive is known), or the virtual drive itself. Otherwise look beside this program. */
static void find_iso(void) {
	wchar_t me[MAX_PATH]; GetModuleFileNameW(NULL, me, MAX_PATH); wchar_t root[4] = {me[0], L':', L'\\', 0};
	if (GetDriveTypeW(root) == DRIVE_CDROM) {
		wchar_t v[16]; swprintf(v, 16, L"\\\\.\\%lc:", me[0]); HANDLE h = CreateFileW(v, 0, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL, OPEN_EXISTING, 0, NULL);
		if (h != INVALID_HANDLE_VALUE) { static BYTE b[4096]; ULONG sz = sizeof b; STORAGE_DEPENDENCY_INFO *di = (void *)b; di->Version = STORAGE_DEPENDENCY_INFO_VERSION_2;
			if (GetStorageDependencyInformation(h, GET_STORAGE_DEPENDENCY_FLAG_HOST_VOLUMES, sz, di, &sz) == ERROR_SUCCESS && di->NumberEntries) {
				wchar_t f[MAX_PATH]; swprintf(f, MAX_PATH, L"%ls%ls", di->Version2Entries[0].HostVolumeName, di->Version2Entries[0].DependentVolumeRelativePath);
				if (GetFileAttributesW(f) != INVALID_FILE_ATTRIBUTES) { CloseHandle(h); SetWindowTextW(hIso, f); return; } }
			CloseHandle(h); }
		SetWindowTextW(hIso, v); return;
	}
	wchar_t pat[MAX_PATH]; wcscpy(pat, me); wchar_t *s = wcsrchr(pat, L'\\'); if (s) wcscpy(s + 1, L"mercury*.iso"); WIN32_FIND_DATAW fd; HANDLE f = FindFirstFileW(pat, &fd); if (f != INVALID_HANDLE_VALUE) { if (s) wcscpy(s + 1, fd.cFileName); SetWindowTextW(hIso, pat); FindClose(f); }
}
/* Download: GitHub takes files up to 2 GiB, so the image is published as .part1 and .part2 beside its .sha256.
 * Both parts go into one .iso next to this program (or in Downloads), hashed as they arrive; a mismatch deletes it. */
#define IMG_PATH L"/MercProjects/Mercury/releases/download/v1.0-beta/mercury-1-trident-amd64.iso"
static wchar_t dl_out[MAX_PATH];
static HINTERNET dl_get(HINTERNET s, HINTERNET *conn, const wchar_t *path, ULONGLONG *len) {
	*conn = WinHttpConnect(s, L"github.com", INTERNET_DEFAULT_HTTPS_PORT, 0); if (!*conn) return NULL;
	HINTERNET r = WinHttpOpenRequest(*conn, L"GET", path, NULL, WINHTTP_NO_REFERER, WINHTTP_DEFAULT_ACCEPT_TYPES, WINHTTP_FLAG_SECURE); DWORD st = 0, n = sizeof st; wchar_t cl[32];
	if (!r || !WinHttpSendRequest(r, WINHTTP_NO_ADDITIONAL_HEADERS, 0, WINHTTP_NO_REQUEST_DATA, 0, 0, 0) || !WinHttpReceiveResponse(r, NULL)
		|| !WinHttpQueryHeaders(r, WINHTTP_QUERY_STATUS_CODE | WINHTTP_QUERY_FLAG_NUMBER, NULL, &st, &n, NULL) || st != 200) { if (r) WinHttpCloseHandle(r); return NULL; }
	n = sizeof cl; *len = WinHttpQueryHeaders(r, WINHTTP_QUERY_CONTENT_LENGTH, NULL, cl, &n, NULL) ? _wcstoui64(cl, NULL, 10) : 0; return r;
}
static DWORD WINAPI downloader(LPVOID _) {
	const wchar_t *err = NULL; static wchar_t ebuf[300]; wchar_t tmp[MAX_PATH], path[300]; HINTERNET s = NULL, c[3] = {0}, r[3] = {0}; HANDLE f = INVALID_HANDLE_VALUE;
	BCRYPT_ALG_HANDLE alg = NULL; BCRYPT_HASH_HANDLE hh = NULL; BYTE dig[32], *buf = NULL; char want[65] = ""; ULONGLONG len[3] = {0}, total, done = 0; DWORD n;
	s = WinHttpOpen(L"Mercury-Setup", WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY, WINHTTP_NO_PROXY_NAME, WINHTTP_NO_PROXY_BYPASS, 0); if (!s) { err = L"Windows couldn't start a download."; goto out; }
	if (!(r[0] = dl_get(s, &c[0], IMG_PATH L".sha256", &len[0]))) { err = L"Mercury's download page couldn't be reached. Check the internet connection."; goto out; }
	if (!WinHttpReadData(r[0], want, 64, &n) || n != 64) { err = L"The published checksum couldn't be read. Nothing was downloaded."; goto out; } want[64] = 0;
	for (int i = 1; i <= 2; i++) { swprintf(path, 300, IMG_PATH L".part%d", i); if (!(r[i] = dl_get(s, &c[i], path, &len[i])) || !len[i]) { swprintf(ebuf, 300, L"Part %d of the image couldn't be downloaded.", i); err = ebuf; goto out; } }
	total = len[1] + len[2];
	{ ULARGE_INTEGER fr; wchar_t dir[MAX_PATH]; wcscpy(dir, dl_out); *wcsrchr(dir, L'\\') = 0; if (GetDiskFreeSpaceExW(dir, &fr, NULL, NULL) && fr.QuadPart < total + 100000000ULL) { err = L"There isn't enough free space for the 4 GB image next to Mercury Setup. Free some space and try again."; goto out; } }
	swprintf(tmp, MAX_PATH, L"%ls.download", dl_out); f = CreateFileW(tmp, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_FLAG_SEQUENTIAL_SCAN, NULL);
	if (f == INVALID_HANDLE_VALUE) { err = L"The image couldn't be saved next to Mercury Setup. Move Mercury Setup to your Downloads folder and try again."; goto out; }
	if (BCryptOpenAlgorithmProvider(&alg, BCRYPT_SHA256_ALGORITHM, NULL, 0) || BCryptCreateHash(alg, &hh, NULL, 0, NULL, 0, 0) || !(buf = VirtualAlloc(NULL, BLOCK, MEM_COMMIT, PAGE_READWRITE))) { err = L"Windows couldn't check the download."; goto out; }
	for (int i = 1; i <= 2; i++) { ULONGLONG start = done, l;
		/* reopened when its turn comes: an idle connection is dropped while the other part downloads */
		WinHttpCloseHandle(r[i]); WinHttpCloseHandle(c[i]); r[i] = c[i] = NULL; swprintf(path, 300, IMG_PATH L".part%d", i);
		if (!(r[i] = dl_get(s, &c[i], path, &l)) || l != len[i]) { err = L"The download was interrupted. Try again."; goto out; }
		for (;;) { DWORD got = 0, wr; if (!WinHttpReadData(r[i], buf, BLOCK, &got)) { err = L"The download was interrupted. Try again."; goto out; } if (!got) break;
		if (!WriteFile(f, buf, got, &wr, NULL) || wr != got) { err = L"Saving the download failed. The drive may be full."; goto out; } BCryptHashData(hh, buf, got, 0); done += got; PostMessageW(hwnd, WM_DLPROG, (WPARAM)(done * 1000 / total), (LPARAM)(done >> 20)); }
		if (done - start != len[i]) { err = L"The download was cut short. Try again."; goto out; } }
	if (done != total) { err = L"The download was cut short. Try again."; goto out; }
	BCryptFinishHash(hh, dig, 32, 0); { char hex[65]; for (int i = 0; i < 32; i++) sprintf(hex + i * 2, "%02x", dig[i]); if (_stricmp(hex, want)) { err = L"The download doesn't match Mercury's published checksum, so it was deleted. Try again."; goto out; } }
	CloseHandle(f); f = INVALID_HANDLE_VALUE; if (!MoveFileExW(tmp, dl_out, MOVEFILE_REPLACE_EXISTING)) err = L"The finished image couldn't be renamed.";
out:
	if (f != INVALID_HANDLE_VALUE) CloseHandle(f); if (err) DeleteFileW(tmp); if (buf) VirtualFree(buf, 0, MEM_RELEASE); if (hh) BCryptDestroyHash(hh); if (alg) BCryptCloseAlgorithmProvider(alg, 0);
	for (int i = 0; i < 3; i++) { if (r[i]) WinHttpCloseHandle(r[i]); if (c[i]) WinHttpCloseHandle(c[i]); } if (s) WinHttpCloseHandle(s);
	PostMessageW(hwnd, WM_DLDONE, 0, (LPARAM)err); return 0;
}
static void download(void) {
	if (busy) return; wchar_t me[MAX_PATH]; GetModuleFileNameW(NULL, me, MAX_PATH); wchar_t *sl = wcsrchr(me, L'\\'); if (sl) sl[1] = 0;
	/* next to this program, unless that's a read-only place such as a mounted disc */
	wchar_t root[4] = {me[0], L':', L'\\', 0}; if (GetDriveTypeW(root) == DRIVE_CDROM || !sl) { DWORD n = GetEnvironmentVariableW(L"USERPROFILE", me, MAX_PATH - 40); if (!n) return; wcscat(me, L"\\Downloads\\"); }
	swprintf(dl_out, MAX_PATH, L"%lsmercury-1-trident-amd64.iso", me);
	busy = 1; ShowWindow(hProg, SW_SHOW); SendMessageW(hProg, PBM_SETPOS, 0, 0); status(L"Connecting to GitHub\x2026"); update(); CreateThread(NULL, 0, downloader, NULL, 0, NULL);
}
static void browse(void) { wchar_t f[MAX_PATH] = L""; OPENFILENAMEW o = {sizeof o}; o.hwndOwner = hwnd; o.lpstrFilter = L"ISO images\0*.iso\0All files\0*.*\0"; o.lpstrFile = f; o.nMaxFile = MAX_PATH; o.Flags = OFN_FILEMUSTEXIST; if (GetOpenFileNameW(&o)) { SetWindowTextW(hIso, f); refresh(); update(); } }

static wchar_t job_iso[MAX_PATH]; static struct drive job_drive; static int job_install;
static ULONGLONG src_size(HANDLE h) { GET_LENGTH_INFORMATION l; DWORD m; if (DeviceIoControl(h, IOCTL_DISK_GET_LENGTH_INFO, NULL, 0, &l, sizeof l, &m, NULL)) return l.Length.QuadPart; LARGE_INTEGER s; return GetFileSizeEx(h, &s) ? (ULONGLONG)s.QuadPart : 0; }
/* Windows refuses raw writes over mounted volumes, so every volume on this disk (with or without a letter) is locked and dismounted first. */
static void lock_volumes(int disk, HANDLE *held, int *n, int cap) {
	wchar_t vol[MAX_PATH]; HANDLE f = FindFirstVolumeW(vol, MAX_PATH); if (f == INVALID_HANDLE_VALUE) return;
	do { if (!(volume_disks(vol) >> disk & 1) || *n >= cap) continue; size_t l = wcslen(vol); if (l && vol[l - 1] == L'\\') vol[l - 1] = 0;
		HANDLE h = CreateFileW(vol, GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL, OPEN_EXISTING, 0, NULL); if (h == INVALID_HANDLE_VALUE) continue;
		DWORD m; DeviceIoControl(h, FSCTL_LOCK_VOLUME, NULL, 0, NULL, 0, &m, NULL); DeviceIoControl(h, FSCTL_DISMOUNT_VOLUME, NULL, 0, NULL, 0, &m, NULL); held[(*n)++] = h; } while (FindNextVolumeW(f, vol, MAX_PATH));
	FindVolumeClose(f);
}
/* After a verified write: a boot entry for the drive's EFI partition, BootNext pointing at it, and MerloaderSetup so
 * Merloader goes straight to setup. BootOrder isn't touched, so later starts go to Windows as before. */
static const wchar_t *firmware_prepare(const BYTE *img, DWORD imglen, int *slot_out) {
	if (!privilege(SE_SYSTEM_ENVIRONMENT_NAME)) return L"Windows didn't allow changing the boot settings (SeSystemEnvironmentPrivilege).";
	uint32_t part; uint64_t start, size; uint8_t guid[16];
	if (imglen < 2048 || gpt_find_esp(img + 512, img + 1024, imglen - 1024, &part, &start, &size, guid)) return L"The image has no EFI partition, so this PC can't be told to start it.";
	uint8_t opt[512]; int ol = build_load_option(opt, sizeof opt, "Mercury Setup", part, start, size, guid, "\\EFI\\BOOT\\BOOTX64.EFI"); if (ol < 0) return L"Couldn't build the boot entry.";
	int slot = -1; BYTE b[4096]; wchar_t n[16];
	for (int i = 0; i < 0x200; i++) { swprintf(n, 16, L"Boot%04X", i); DWORD l = GetFirmwareEnvironmentVariableW(n, GV, b, sizeof b);
		if (!l) { if (GetLastError() == ERROR_ENVVAR_NOT_FOUND && slot < 0) slot = i; continue; }
		if (l > 6 + 28 && !memcmp(b + 6, L"Mercury Setup", 28)) { slot = i; break; } }
	if (slot < 0) return L"The firmware has no free boot entry.";
	swprintf(n, 16, L"Boot%04X", slot); UINT16 next = (UINT16)slot; UINT32 one = 1; const DWORD A = 7;   /* non-volatile, boot service, runtime */
	if (!SetFirmwareEnvironmentVariableExW(n, GV, opt, ol, A)) return L"The firmware refused the new boot entry.";
	if (!SetFirmwareEnvironmentVariableExW(L"BootNext", GV, &next, 2, A)) return L"The firmware refused BootNext.";
	if (!SetFirmwareEnvironmentVariableExW(L"MerloaderSetup", MV, &one, 4, A)) return L"The firmware refused the setup flag.";
	*slot_out = slot; return NULL;
}
static DWORD WINAPI worker(LPVOID _) {
	const wchar_t *err = NULL; static wchar_t ebuf[300]; HANDLE held[64]; int nh = 0, slot = -1; HANDLE src = INVALID_HANDLE_VALUE, dst = INVALID_HANDLE_VALUE; BYTE *a = NULL, *b = NULL, *head = NULL; ULONGLONG size, done = 0; DWORD headlen = 0;
	src = CreateFileW(job_iso, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL, OPEN_EXISTING, FILE_FLAG_SEQUENTIAL_SCAN, NULL); if (src == INVALID_HANDLE_VALUE) { err = L"The image couldn't be opened."; goto out; }
	size = src_size(src); if (!size) { err = L"The image is empty or can't be read."; goto out; } if (size > job_drive.size) { err = L"That drive is too small for this image."; goto out; }
	if (path_disks(job_iso) >> job_drive.num & 1) { err = L"The Mercury image is stored on that drive. Nothing was written."; goto out; }
	a = VirtualAlloc(NULL, BLOCK, MEM_COMMIT, PAGE_READWRITE); b = VirtualAlloc(NULL, BLOCK, MEM_COMMIT, PAGE_READWRITE); head = VirtualAlloc(NULL, 65536, MEM_COMMIT, PAGE_READWRITE); if (!a || !b || !head) { err = L"Out of memory."; goto out; }
	/* The image's partition table must fit inside what can be read, or the drive would be written without its EFI partition. */
	if (!ReadFile(src, head, 65536, &headlen, NULL) || headlen < 2048) { err = L"Reading the image failed."; goto out; }
	{ uint32_t pn; uint64_t ps, pz; uint8_t g[16]; if (!gpt_find_esp(head + 512, head + 1024, headlen - 1024, &pn, &ps, &pz, g) && (ps + pz) * 512 > size) { err = L"This copy of the image is cut short. Open the .iso file itself with Browse."; goto out; }
		else if (job_install && gpt_find_esp(head + 512, head + 1024, headlen - 1024, &pn, &ps, &pz, g)) { err = L"This image can't install from Windows (it has no EFI partition)."; goto out; } }
	lock_volumes(job_drive.num, held, &nh, 64); wchar_t p[32]; swprintf(p, 32, L"\\\\.\\PhysicalDrive%d", job_drive.num);
	dst = CreateFileW(p, GENERIC_READ | GENERIC_WRITE, 0, NULL, OPEN_EXISTING, FILE_FLAG_NO_BUFFERING | FILE_FLAG_WRITE_THROUGH, NULL); if (dst == INVALID_HANDLE_VALUE) { swprintf(ebuf, 300, L"The drive couldn't be opened for writing (error %lu). Close anything using it and try again.", GetLastError()); err = ebuf; goto out; }
	/* Re-check right before writing: the drive could have been swapped since it was selected. */
	{ GET_LENGTH_INFORMATION l; DWORD m; if (!DeviceIoControl(dst, IOCTL_DISK_GET_LENGTH_INFO, NULL, 0, &l, sizeof l, &m, NULL) || (ULONGLONG)l.Length.QuadPart != job_drive.size || (windows_disks() >> job_drive.num & 1) || holds_winboot(dst)) { err = L"The drive changed since you selected it. Nothing was written."; goto out; } }
	for (int pass = 0; pass < 2; pass++) { LARGE_INTEGER z = {0}; SetFilePointerEx(src, z, NULL, FILE_BEGIN); SetFilePointerEx(dst, z, NULL, FILE_BEGIN); done = 0;
		while (done < size) { DWORD want = (size - done) < BLOCK ? (DWORD)(size - done) : BLOCK, got = 0, wr = 0; if (!ReadFile(src, a, want, &got, NULL) || !got) { err = L"Reading the image failed."; goto out; } DWORD al = (got + 4095) & ~4095u; if (got < al) ZeroMemory(a + got, al - got);
			if (!pass) { if (!WriteFile(dst, a, al, &wr, NULL) || wr != al) { swprintf(ebuf, 300, L"Writing failed (error %lu). This drive may be faulty.", GetLastError()); err = ebuf; goto out; } }
			else { if (!ReadFile(dst, b, al, &wr, NULL) || wr != al || memcmp(a, b, got)) { err = L"Checking what was written failed. This drive may be faulty."; goto out; } }
			done += got; PostMessageW(hwnd, WM_PROG, (WPARAM)(pass ? 700 + done * 280 / size : done * 700 / size), pass); }
		FlushFileBuffers(dst); }
	if (job_install) { PostMessageW(hwnd, WM_PROG, 990, 2); err = firmware_prepare(head, headlen, &slot); }
out:
	if (a) VirtualFree(a, 0, MEM_RELEASE); if (b) VirtualFree(b, 0, MEM_RELEASE); if (head) VirtualFree(head, 0, MEM_RELEASE);
	if (dst != INVALID_HANDLE_VALUE) { DWORD m; DeviceIoControl(dst, IOCTL_DISK_UPDATE_PROPERTIES, NULL, 0, NULL, 0, &m, NULL); CloseHandle(dst); } if (src != INVALID_HANDLE_VALUE) CloseHandle(src); for (int i = 0; i < nh; i++) CloseHandle(held[i]);
	PostMessageW(hwnd, WM_DONE, 0, (LPARAM)err); return 0;
}

static HWND add(int pg, HWND c) { if (pg >= 0) ctls[pg][nctl[pg]++] = c; return c; }
static HWND label(int pg, const wchar_t *t, int x, int y, int w, int h, HFONT f) { HWND c = CreateWindowW(L"STATIC", t, WS_CHILD | SS_NOPREFIX, x, y, w, h, hwnd, NULL, NULL, NULL); SendMessageW(c, WM_SETFONT, (WPARAM)f, TRUE); return add(pg, c); }
static HWND ctl(int pg, const wchar_t *cls, const wchar_t *t, DWORD st, int x, int y, int w, int h, int id) { if (!wcscmp(cls, L"BUTTON")) st = (st & ~0xFu) | BS_OWNERDRAW; HWND c = CreateWindowExW(wcscmp(cls, L"EDIT") ? 0 : WS_EX_CLIENTEDGE, cls, t, WS_CHILD | WS_TABSTOP | st, x, y, w, h, hwnd, (HMENU)(INT_PTR)id, NULL, NULL); SendMessageW(c, WM_SETFONT, (WPARAM)font, TRUE); return add(pg, c); }
static void show(int pg) {
	page = pg; for (int p = 0; p < 3; p++) for (int i = 0; i < nctl[p]; i++) ShowWindow(ctls[p][i], p == pg && (p < 2 || (!busy && job_install)) ? SW_SHOW : SW_HIDE);
	int work = pg == 2 && busy; ShowWindow(hProg, work ? SW_SHOW : SW_HIDE); ShowWindow(hStatus, pg ? SW_SHOW : SW_HIDE);
	if (pg == 0) { SetWindowTextW(hTitle, L"Mercury Setup (Public Beta)"); SetWindowTextW(hSub, L"Install Mercury 1 \"Trident\" on a drive in this PC, or make a Mercury USB drive."); }
	if (pg == 1) { SetWindowTextW(hTitle, mode_install ? L"Where should Mercury go?" : L"Which USB drive?");
		SetWindowTextW(hSub, mode_install ? L"Choose a drive of its own for Mercury. Windows and the drive Windows starts from aren't listed as usable, and stay exactly as they are." : L"The USB drive becomes a Mercury install drive you can start any PC from.");
		SetWindowTextW(hGo, mode_install ? L"Install" : L"Make USB"); refresh(); update();
		{ wchar_t iso[8]; GetWindowTextW(hIso, iso, 8); if (!iso[0] && !busy) status(L"No Mercury image was found next to Mercury Setup. Press Download to get it (about 4 GB, checked before use), or Browse to one you have."); } }
}
static void start(void) {
	int i = (int)SendMessageW(hDrive, CB_GETCURSEL, 0, 0); if (i < 0 || busy || drives[i].refuse) return; job_drive = drives[i]; job_install = mode_install; GetWindowTextW(hIso, job_iso, MAX_PATH);
	wchar_t q[400]; swprintf(q, 400, L"Everything on %ls will be erased%ls.\n\nContinue?", job_drive.name, mode_install ? L", and this PC will restart into Mercury Setup when you're ready" : L"");
	if (MessageBoxW(hwnd, q, L"Last check", MB_YESNO | MB_ICONWARNING | MB_DEFBUTTON2) != IDYES) return;
	busy = 1; show(2); SetWindowTextW(hTitle, mode_install ? L"Installing Mercury Setup" : L"Making your Mercury USB"); SetWindowTextW(hSub, L"Don't turn off this PC or unplug the drive."); SendMessageW(hProg, PBM_SETPOS, 0, 0); status(L"Starting\x2026"); CreateThread(NULL, 0, worker, NULL, 0, NULL);
}
static void restart(void) { privilege(SE_SHUTDOWN_NAME); if (!ExitWindowsEx(EWX_REBOOT, SHTDN_REASON_MAJOR_OPERATINGSYSTEM | SHTDN_REASON_MINOR_INSTALLATION | SHTDN_REASON_FLAG_PLANNED)) status(L"Windows didn't restart. Restart from the Start menu; Mercury Setup starts next."); }
static LRESULT CALLBACK proc(HWND h, UINT m, WPARAM w, LPARAM l) { switch (m) {
	case WM_CREATE: {
		hwnd = h; font = CreateFontW(-15, 0, 0, 0, 400, 0, 0, 0, 0, 0, 0, CLEARTYPE_QUALITY, 0, L"Segoe UI"); bold = CreateFontW(-30, 0, 0, 0, 600, 0, 0, 0, 0, 0, 0, CLEARTYPE_QUALITY, 0, L"Segoe UI Variable Display"); big = CreateFontW(-18, 0, 0, 0, 600, 0, 0, 0, 0, 0, 0, CLEARTYPE_QUALITY, 0, L"Segoe UI");
		hTitle = label(-1, L"", 32, 24, 620, 42, bold); hSub = label(-1, L"", 32, 70, 620, 44, font); ShowWindow(hTitle, SW_SHOW); ShowWindow(hSub, SW_SHOW);
		HWND bi = ctl(0, L"BUTTON", L"Install on this PC\nMercury gets a drive of its own. Restart, and you finish on Mercury.", BS_MULTILINE | BS_LEFT, 32, 130, 620, 84, ID_INSTALL);
		ctl(0, L"BUTTON", L"Make a USB drive\nFor installing on another PC, or trying Mercury without installing.", BS_MULTILINE | BS_LEFT, 32, 226, 620, 70, ID_USB);
		hNote = label(0, L"", 32, 310, 620, 60, font);
		if (ram_mb < 768) { EnableWindow(bi, FALSE); swprintf(statusText, 600, L"This PC has %u MB of memory; Mercury needs at least 1 GB, so it can't be installed here. You can still make a USB drive for another PC.", ram_mb); SetWindowTextW(hNote, statusText); }
		else if (!uefi) { EnableWindow(bi, FALSE); SetWindowTextW(hNote, L"This PC starts in legacy BIOS mode, so it can't be told to start Mercury Setup. Make a USB drive and start from it instead."); }
		else if (secureboot) SetWindowTextW(hNote, L"Secure Boot is on. Mercury Setup can't start until it's turned off in this PC's firmware settings (UEFI setup).");
		else SetWindowTextW(hNote, L"Minimum: 64-bit processor, 1 GB memory, 30 GB drive.  Recommended: Ryzen 5 2600, 16 GB DDR4, RTX 2060 6 GB.");
		label(1, L"Image", 32, 132, 70, 22, font); hIso = ctl(1, L"EDIT", L"", ES_AUTOHSCROLL, 110, 130, 340, 26, ID_ISO); ctl(1, L"BUTTON", L"Browse\x2026", 0, 460, 129, 92, 28, ID_BROWSE); ctl(1, L"BUTTON", L"Download", 0, 560, 129, 92, 28, ID_DOWNLOAD);
		label(1, L"Drive", 32, 172, 70, 22, font); hDrive = ctl(1, L"COMBOBOX", L"", CBS_DROPDOWNLIST | WS_VSCROLL, 110, 170, 440, 240, ID_DRIVE); ctl(1, L"BUTTON", L"Refresh", 0, 560, 169, 92, 28, ID_REFRESH);
		label(1, L"Everything on the selected drive will be erased. Type ERASE to confirm:", 32, 216, 600, 22, font); hConfirm = ctl(1, L"EDIT", L"", 0, 32, 242, 160, 26, ID_CONFIRM);
		hBack = ctl(1, L"BUTTON", L"Back", 0, 452, 390, 92, 32, ID_BACK); hGo = ctl(1, L"BUTTON", L"Install", BS_DEFPUSHBUTTON | WS_DISABLED, 552, 390, 100, 32, ID_GO);
		hProg = CreateWindowW(PROGRESS_CLASSW, NULL, WS_CHILD, 32, 150, 620, 18, h, (HMENU)ID_PROG, NULL, NULL); SendMessageW(hProg, PBM_SETRANGE32, 0, 1000);
		hStatus = label(-1, L"", 32, 290, 620, 84, font);
		ctl(2, L"BUTTON", L"Restart now", BS_DEFPUSHBUTTON, 532, 390, 120, 32, ID_RESTART); ctl(2, L"BUTTON", L"Restart later", 0, 400, 390, 120, 32, ID_LATER);
		find_iso(); show(0); return 0; }
	case WM_DRAWITEM: {   /* rounded dark buttons; the two choices on the first page are cards with a title and a line under it */
		DRAWITEMSTRUCT *d = (void *)l; HDC dc = d->hDC; RECT r = d->rcItem; wchar_t t[300]; GetWindowTextW(d->hwndItem, t, 300);
		int dis = d->itemState & ODS_DISABLED, down = d->itemState & ODS_SELECTED, prim = d->CtlID == ID_GO || d->CtlID == ID_RESTART, cardb = d->CtlID == ID_INSTALL || d->CtlID == ID_USB;
		FillRect(dc, &r, bg); HBRUSH br = CreateSolidBrush(prim && !dis ? (down ? RGB(200, 200, 198) : RGB(236, 236, 234)) : down ? RGB(66, 66, 72) : RGB(40, 40, 45)); HPEN pen = CreatePen(PS_SOLID, 1, dis ? RGB(52, 52, 56) : RGB(96, 96, 104));
		HGDIOBJ ob = SelectObject(dc, br), op = SelectObject(dc, pen); RoundRect(dc, r.left, r.top, r.right, r.bottom, cardb ? 22 : 14, cardb ? 22 : 14); SelectObject(dc, ob); SelectObject(dc, op); DeleteObject(br); DeleteObject(pen);
		SetBkMode(dc, TRANSPARENT); SetTextColor(dc, dis ? RGB(112, 112, 118) : prim ? RGB(18, 18, 20) : RGB(236, 236, 234));
		if (cardb) { wchar_t *nl = wcschr(t, L'\n'); if (nl) *nl = 0; RECT a = {r.left + 20, r.top + 14, r.right - 20, r.top + 42}; SelectObject(dc, big); DrawTextW(dc, t, -1, &a, DT_LEFT | DT_SINGLELINE | DT_VCENTER);
			if (nl) { RECT b2 = {r.left + 20, r.top + 42, r.right - 20, r.bottom - 8}; SelectObject(dc, font); SetTextColor(dc, dis ? RGB(100, 100, 106) : RGB(176, 176, 182)); DrawTextW(dc, nl + 1, -1, &b2, DT_LEFT | DT_WORDBREAK); } }
		else { SelectObject(dc, font); DrawTextW(dc, t, -1, &r, DT_CENTER | DT_SINGLELINE | DT_VCENTER); }
		return TRUE; }
	case WM_CTLCOLORSTATIC: SetBkColor((HDC)w, RGB(18, 18, 20)); SetTextColor((HDC)w, (HWND)l == hNote ? RGB(255, 196, 120) : RGB(236, 236, 234)); return (LRESULT)bg;
	case WM_COMMAND: switch (LOWORD(w)) {
		case ID_INSTALL: mode_install = 1; show(1); break; case ID_USB: mode_install = 0; show(1); break; case ID_BACK: if (!busy) show(0); break;
		case ID_BROWSE: browse(); break; case ID_DOWNLOAD: download(); break; case ID_REFRESH: refresh(); update(); break; case ID_DRIVE: case ID_CONFIRM: case ID_ISO: update(); break;
		case ID_GO: start(); break; case ID_RESTART: restart(); break; case ID_LATER: DestroyWindow(h); break; } return 0;
	case WM_PROG: SendMessageW(hProg, PBM_SETPOS, w, 0); swprintf(statusText, 600, l == 2 ? L"Setting this PC to start Mercury Setup once\x2026" : l ? L"Checking what was written: %d%%" : L"Writing: %d%%", (int)(w / 10)); status(statusText); return 0;
	case WM_DLPROG: SendMessageW(hProg, PBM_SETPOS, w, 0); swprintf(statusText, 600, L"Downloading Mercury: %d%% (%d MB)", (int)(w / 10), (int)l); status(statusText); return 0;
	case WM_DLDONE: busy = 0; ShowWindow(hProg, SW_HIDE);
		if (l) status((const wchar_t *)l); else { SetWindowTextW(hIso, dl_out); refresh(); status(L"Downloaded and checked against Mercury's published checksum."); }
		update(); return 0;
	case WM_DONE: busy = 0;
		if (l) { show(1); swprintf(statusText, 600, L"%ls", (const wchar_t *)l); status(statusText); update(); return 0; }
		SendMessageW(hProg, PBM_SETPOS, 1000, 0);
		show(2);
		if (job_install) { SetWindowTextW(hTitle, L"Ready to install"); SetWindowTextW(hSub, L"Restart, and Mercury Setup starts on its own. Choose \u201cStart Mercury by default\u201d there if you want Mercury to be what this PC starts.");
			status(L"Only the next start goes to Mercury Setup; if you don't finish, this PC starts Windows as before. Windows and your other drives weren't changed."); }
		else { SetWindowTextW(hTitle, L"Your Mercury USB is ready"); SetWindowTextW(hSub, L"Restart, open this PC's boot menu (often F12, F11 or Esc), and choose the USB drive."); status(L""); }
		return 0;
	case WM_CLOSE: if (busy && MessageBoxW(h, L"Writing is in progress. Stopping now leaves the drive unusable. Stop?", L"Mercury Setup", MB_YESNO | MB_ICONWARNING | MB_DEFBUTTON2) != IDYES) return 0; DestroyWindow(h); return 0;
	case WM_DESTROY: PostQuitMessage(0); return 0; }
	return DefWindowProcW(h, m, w, l); }
int WINAPI wWinMain(HINSTANCE inst, HINSTANCE p, PWSTR c, int show_) {
	INITCOMMONCONTROLSEX ic = {sizeof ic, ICC_PROGRESS_CLASS | ICC_STANDARD_CLASSES}; InitCommonControlsEx(&ic); bg = CreateSolidBrush(RGB(18, 18, 20));
	MEMORYSTATUSEX ms = {sizeof ms}; if (GlobalMemoryStatusEx(&ms)) ram_mb = (unsigned)(ms.ullTotalPhys >> 20);
	FIRMWARE_TYPE ft = FirmwareTypeUnknown; GetFirmwareType(&ft); uefi = ft == FirmwareTypeUefi;
	if (uefi && privilege(SE_SYSTEM_ENVIRONMENT_NAME)) { BYTE sb = 0; if (GetFirmwareEnvironmentVariableW(L"SecureBoot", GV, &sb, 1) == 1) secureboot = sb == 1; find_winboot(); }
	WNDCLASSW wc = {0}; wc.lpfnWndProc = proc; wc.hInstance = inst; wc.hCursor = LoadCursorW(NULL, (LPCWSTR)IDC_ARROW); wc.hbrBackground = bg; wc.lpszClassName = L"MercurySetup"; wc.hIcon = LoadIconW(inst, MAKEINTRESOURCEW(1)); RegisterClassW(&wc);
	RECT r = {0, 0, 684, 446}; AdjustWindowRect(&r, WS_OVERLAPPED | WS_CAPTION | WS_SYSMENU | WS_MINIMIZEBOX, FALSE);
	HWND h = CreateWindowW(L"MercurySetup", L"Mercury Setup", WS_OVERLAPPED | WS_CAPTION | WS_SYSMENU | WS_MINIMIZEBOX, CW_USEDEFAULT, CW_USEDEFAULT, r.right - r.left, r.bottom - r.top, NULL, NULL, inst, NULL); ShowWindow(h, show_);
	MSG m; while (GetMessageW(&m, NULL, 0, 0)) { if (!IsDialogMessageW(h, &m)) { TranslateMessage(&m); DispatchMessageW(&m); } } return 0; }
