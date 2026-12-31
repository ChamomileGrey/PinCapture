# 핀캡처 코드 구조 (ARCHITECTURE)

새 유지보수 담당자용 `pincapture.py` 지도. 앱 전체가 저장소 루트의 파일 하나(약 7,800줄)에 있다.

- 작성 기준: `APP_VERSION = "0.11.0"` (2026-12-31). 내용이 코드와 다르면 **코드가 맞다**.
- 줄 번호는 금방 바뀌므로 쓰지 않음. 함수·클래스 이름으로 찾을 것 (`Ctrl+F` / `grep -n "def 이름"`).
- 아래 절 순서 = 파일 안의 순서.
- 관련: 실행·빌드 안내 `docs/DEVELOPMENT.md` (일부 오래됨), 빌드 `installer/build.py`, 설치 스크립트 `installer/PinCapture.iss`, 시험 `tests/`, 설치 파일 시험 `installer/try_setup.py` (자동 빌드에서만).

`pincapture.py` 는 루트에서 옮기지 말 것. 소유자의 바로가기가 `D:\Tools\PinCapture\pincapture.py` 를 직접 실행하고, `installer/PinCapture.spec`·`installer/build.py`·`tests/` 가 이 경로에서 import 한다.

---

## 0. 한눈에 보기

| 구역 (파일 순서) | 주요 이름 | 하는 일 |
|---|---|---|
| 1. 부트스트랩 | `launch_argv`, `app_dir`, `_setup_logging`, `_excepthook`, `_handle_missing_deps`, `_singleton_name` | import 되는 순간 로그·예외 처리 설치, PySide6 없으면 다른 Python 으로 재실행 |
| 2. 설정 | `DEFAULTS`, `load_config`, `save_config`, `keep_broken_config` | `~/.pincapture/config.json` |
| 3. 아이콘 | `make_icon`, `make_app_icon` | 이미지 파일 없이 `QPainter` 로 그림 |
| 4. 캡처 백엔드 | `grab_screen_raw`, `is_pure_black`, `is_mostly_black`, `screens_capture_blocked`, `crop_from_screen`, `capture_active_window` | 화면/창 픽셀 얻기, 캡처 차단 감지 |
| 5. 영역 선택 | `SelectionOverlay`, `RegionCaptureSession` | 모니터마다 정지 화면 오버레이 |
| 6. 핀 창 | `PinWindow`, `recognize_image`, `RecentPinStore` | 항상 위 이미지, OCR, 투명도·클릭 통과, 최근 핀 |
| 7. 보관함 | `HistoryEntry`, `PreviewPane`, `CaptureList` | 캡처 기록 1건, 큰 미리보기, 이전 캡처 목록 |
| 8. 전역 단축키 | `_HotkeyWindow`, `_HotkeyHook`, `_HotkeyFilter`, `HotkeyManager` | Win32 `RegisterHotKey` 등록, `WM_HOTKEY` 받기, 겹친 조합 먼저 받기 |
| 9. 작업 표시줄 식별 | `set_window_taskbar_identity`, `write_shortcut`, `show_in_folder`, `force_foreground` | AppUserModelID·재실행 정보, `.lnk` 파일 쓰기, 탐색기에서 파일 보여 주기, 창 전경 전환 |
| 10. 바로가기 | `create_shortcut`, `startup_enabled`, `set_startup` | 바탕화면·시작 프로그램·시작 메뉴 `.lnk`, 자동 실행 켜고 끄기 |
| 11. 설정 창 | `ScrollDialog`, `SettingsDialog` | 설정 편집 |
| 12. 메인 창 | `ToolButton`, `MainToolbar` | UI, 트레이, 중복 실행 수신, 캡처 파이프라인, 보관함, 종료 |
| 13. 자가 점검 | `run_selftest` | `--selftest`: 창들을 PNG 로 렌더링 |
| 14. 종료 요청 | `_send_quit_to_running` | `--quit`: 실행 중인 인스턴스 종료 |
| 15. 진입점 | `main` | 인수 처리, 단일 인스턴스, 뮤텍스, 메인 창 |

실행 중 객체 관계:

```mermaid
flowchart LR
    main["main()"] --> TB["MainToolbar"]
    main -.->|"--quit"| SQ["_send_quit_to_running()"]
    main -.->|"--selftest"| ST["run_selftest()"]
    TB --> SRV["QLocalServer (SINGLETON_NAME)"]
    TB --> HK["HotkeyManager (WM_HOTKEY 창)"]
    TB --> TR["QSystemTrayIcon"]
    TB --> RS["RegionCaptureSession"]
    RS --> OV["SelectionOverlay x 모니터 수"]
    TB --> PW["PinWindow x N (_pins)"]
    TB --> H["history: HistoryEntry 목록"]
    TB --> UI["PreviewPane + CaptureList (listw)"]
    TB --> SD["SettingsDialog (열 때마다 새로)"]
    TB --> CB["캡처 백엔드 함수"]
```

---

## 1. 부트스트랩 (import 할 때 실행됨)

파일 맨 위 코드는 `import pincapture` 만으로 실행된다. 순서:

| 순서 | 이름 | 내용 |
|---|---|---|
| 1 | `IS_WINDOWS`, `APP_NAME`, `APP_VERSION`, `APP_USER_MODEL_ID`, `APP_MUTEX_NAME`, `FROZEN`, `_APP_MUTEX` | 상수. `APP_VERSION` 이 버전의 유일한 출처 (`build.py`·CI 가 정규식으로 읽음). `FROZEN` = PyInstaller EXE 로 실행 중 |
| 2 | `launch_argv(*extra)` | 자기 자신을 다시 실행하는 명령. EXE 면 `[PinCapture.exe, ...]`, 소스면 `[pythonw.exe, pincapture.py, ...]`. 바로가기·작업 표시줄 재실행·다시 시작이 모두 이걸 씀 |
| 3 | `app_dir()` | 프로그램 폴더 (바로가기 "시작 위치", 재시작 `cwd`) |
| 4 | `_CONFIG_DIR`, `LOG_PATH` | `Path.home()/.pincapture`, 그 안의 `pincapture.log` — **import 시점에 고정됨** |
| 5 | `_setup_logging()` | `PINCAP_NO_LOG` 가 없으면 stdout/stderr 를 `_Tee` 로 콘솔+로그에 동시 기록. 512 KB 넘으면 `.log.old` 로 회전. 첫 줄에 시각·버전·`exe`/`py`·Python·인수 |
| 6 | `sys.excepthook = _excepthook` | 처리 안 된 예외를 로그에 쓰고 `_msgbox` 로 표시 (pythonw 는 콘솔이 없으므로). 이벤트 루프가 도는 중이면 앱은 계속 돌고 있으니 그렇게 적고, 아니면 켜지 못했다고 적는다 |
| 7 | Qt import | 먼저 `QtCore` 만 `try` 로 import. `ImportError` 면 `_handle_missing_deps` |
| 8 | `_singleton_name()` → `SINGLETON_NAME` | 중복 실행 방지 파이프 이름 (아래 18절) |
| 9 | `ACCENT`, `BG`, `BORDER`, `TEXT`, `TEXT_SUB` … | 색 상수 (스타일시트·아이콘 공용) |

`_handle_missing_deps(err)`:
- `FROZEN` 이면: 구성 요소 손상 안내 메시지 후 종료 코드 1 (다른 Python 을 찾거나 pip 안내 하지 않음).
- 소스 실행이면: `_find_python_with_deps()` 가 `py -0p` 목록, Miniconda/Anaconda, `%LOCALAPPDATA%\Programs\Python\Python3*` 에서 `import PySide6` 되는 Python 을 찾음. 찾으면 `PINCAP_REEXEC=1` 을 붙여 같은 인수로 재실행 (무한 재실행 방지), 콘솔 없이 실행됐으면 `pythonw.exe` 사용. 못 찾으면 `pip install` 명령을 보여 주고 종료 코드 1.

시험에 주는 영향: `CONFIG_DIR`, `LOG_PATH`, `SINGLETON_NAME` 이 import 때 정해지므로 `tests/conftest.py` 는 import **전에** `USERPROFILE`/`HOME`/`PINCAP_NO_LOG`/`QT_QPA_PLATFORM=offscreen` 을 설정하고, import 후 `sys.excepthook` 을 원래대로 되돌린다.

---

## 2. 설정

| 이름 | 내용 |
|---|---|
| `CONFIG_DIR`, `CONFIG_PATH` | `~/.pincapture/`, `~/.pincapture/config.json` |
| `_default_save_dir()` | `QStandardPaths` 사진 폴더 + `PinCapture` (없으면 홈) |
| `DEFAULTS` | 모든 설정 키와 기본값 (아래 표) |
| `load_config()` | `DEFAULTS` 깊은 복사 위에 파일 값을 덮어씀. `hotkeys` 는 키별로 병합. 모르는 키도 보존. 종류가 틀린 값은 그 값만 기본값(`_usable`) — 그대로 쓰면 창을 만들다 예외가 난다. 읽기 실패 시 기본값. `save_dir` 가 비면 `_default_save_dir()`. `filename_prefix` 는 `clean_prefix` 로 Windows 파일 이름에 못 쓰는 글자를 `_` 로 바꾼다 (설정 창도 치는 대로 바꾼다) |
| `save_config(cfg)` | UTF-8, `ensure_ascii=False`, 들여쓰기 2. `QSaveFile` 로 옆에 다 쓴 뒤 바꿔 끼우므로, 쓰다가 꺼지거나 디스크가 꽉 차도 전 파일이 남는다. 못 저장한 이유를 돌려준다(저장했으면 빈 문자열) — 설정 창에서만 알리고 나머지는 로그만 |
| `keep_broken_config()` | 읽을 수 없는 파일을 `config.bad.json` 으로 베끼고, 보여 줄 말을 돌려준다. 읽을 수 있거나 파일이 없으면 빈 문자열 |

`DEFAULTS` 키:

| 키 | 기본값 | 쓰는 곳 |
|---|---|---|
| `save_dir` | `""` → 사진\PinCapture | `_save_image`, `_scan_existing_files`, `_open_folder` |
| `file_format` / `jpg_quality` | `"png"` / `92` | `_save_image` |
| `filename_prefix` | `"캡처"` | `_save_image` (`<접두어>_YYYYmmdd_HHMMSS[_n].<확장자>`) |
| `autosave` | `True` | `_finish` (일반 캡처) |
| `clipboard` | `True` | `_finish`, `_notify` |
| `notify` | `True` | `_notify`, `_copy_selected` |
| `hide_during_capture` | `True` | `capture` |
| `pin_after_capture` | `False` | `_finish` (모든 캡처를 핀으로도) |
| `pin_autosave` | `False` | `_finish` (핀 캡처 저장) |
| `show_viewer_after_capture` | `True` | `_finish` |
| `hotkeys` | `region`/`window`/`full`/`pin`/`reopen_pin`/`clickthrough`/`markup`/`eyedropper`/`ruler` → `<ctrl>+<alt>+a`/`w`/`f`/`q`/`r`/`x`/`m`/`c`/`d` | `HotkeyManager.restart`, 설정 창, 트레이·핀 안내 |
| `recent_pin_limit` | `10` (1~50) | `RecentPinStore` |
| `toolbar_pos` / `window_size` | `None` | `MainToolbar.__init__`, `_save_geometry` |
| `welcome_seen` | `False` | 첫 실행 빠른 안내. `prepare_config()` 가 0.6.x 파일(키 없음)은 `True` 로 저장해 안내를 다시 띄우지 않음 |

`main()` 은 시작할 때 `prepare_config()` 로 읽고 바로 저장해 파일을 만든다. 창 위치·크기는 숨길 때·종료·다시 시작 때 `_save_geometry()` 가 저장.

---

## 3. 아이콘

- `_make_pixmap(size, draw_fn, color)`: 2배 해상도 투명 pixmap 에 `_draw_*` 를 호출.
- `_draw_region`, `_draw_window`, `_draw_full`, `_draw_pin`, `_draw_gear`, `_draw_close`, `_draw_list`: 24px 기준 선화.
- `make_icon(kind, color, size)`: `kind` 문자열 → `_draw_*` 사전. 새 아이콘은 함수 하나 + 사전 항목 하나. 24칸 기준으로 그리고, 16으로 보일 단추에도 24로 그린 것을 줄여 쓴다(16으로 그리면 선이 뭉개진다).
- `make_app_icon(size)`: 파란 둥근 사각형 + 흰 핀. 64px 좌표로 그리고 배율 조정. `installer/build.py` 가 이 함수로 16~256px `.ico` 를 만들므로 바꾸면 EXE 아이콘도 바뀜.

---

## 4. 캡처 백엔드

| 이름 | 내용 |
|---|---|
| `grab_screen_raw(screen)` | `screen.grabWindow(0)` 후 DPR 을 1 로 → 물리 픽셀 그대로의 pixmap |
| `is_pure_black(img)` | `QImage`/`QPixmap` 전체가 `#000000` 인지. RGB32 로 바꾼 뒤 검정으로 채운 이미지와 C++ 비교 (2560x1440 도 수 ms). `None`/빈 이미지는 `False` |
| `is_mostly_black(img)` | 표본 픽셀의 98.5% 이상이 채널당 0~16 이면 `True`. 완전한 검정은 `is_pure_black` |
| `screens_capture_blocked(grabs=None)` | **모든** 모니터 캡처가 거의 전부 검정이면 `True`. `grabs` 를 주면 다시 찍지 않음. 빈 목록은 `False` |
| `screen_under_cursor()` | 마우스가 있는 모니터 (없으면 주 모니터) |

순검정 판정 근거: 실제 화면은 작업 표시줄·글자·커서 때문에 모든 픽셀이 `#000000` 일 수 없다. 보안 프로그램의 "화면 캡처 방지"(예: Teruten WebCube 의 `T_Prevent64.dll` 주입)가 켜지면 GDI 캡처가 통째로 검게 나온다. 핀캡처는 **감지하고 설명만** 한다 (우회 금지, 20절).

`crop_from_screen(area)`: 물리 픽셀로 준 영역을, 그 영역이 가장 많이 걸친 모니터에서 잘라낸다. 어느 모니터에도 없으면 `None`. Qt 는 Windows 에서 모니터의 크기만 배율로 나누고 왼쪽 위 좌표는 물리 픽셀 그대로 둔다.

Windows 전용 창 캡처 (`if IS_WINDOWS:` 블록, `ctypes` 로 user32/gdi32/dwmapi 호출):

| 이름 | 내용 |
|---|---|
| `_BITMAPINFOHEADER`, `_BITMAPINFO` | DIB 구조체 |
| `is_program_window(hwnd)` | 창 캡처의 대상이 되는 창인지. 핀캡처 프로세스의 창(Qt 가 트레이 메뉴용으로 쓰는 숨은 창 포함), Windows 자체의 창(`_SHELL_WINDOWS`: 작업 표시줄, 숨겨진 아이콘, 바탕 화면, 시작 메뉴 등), 보이지 않거나 최소화됐거나 가려 둔(cloaked: 다른 가상 데스크톱 등) 창은 아니다 |
| `_window_under_cursor()` | 커서 아래 창 (`WindowFromPoint` → `GetAncestor(GA_ROOT)`) |
| `_window_rects(hwnd)` | (보이는 프레임 `DWMWA_EXTENDED_FRAME_BOUNDS`, `GetWindowRect`) 물리 픽셀 |
| `_print_window(hwnd)` | 32bpp top-down DIB 에 `PrintWindow(PW_RENDERFULLCONTENT)` → 그림자·투명 테두리를 잘라낸 `QImage`. 가려진 창도 찍힘 |
| `capture_active_window(last_hwnd)` | 앞에 있는 창 → 직전에 쓰던 창(`last_hwnd`) → 커서 아래 창 순서로 `is_program_window` 인 첫 창을 고른다 → `_print_window` → 실패 시 `crop_from_screen`. 찍을 창이 없으면 `None` |

Windows 가 아니면 `capture_active_window` 는 마우스가 있는 모니터 전체를 돌려준다 (시험용).

---

## 5. 영역 선택: `SelectionOverlay` / `RegionCaptureSession`

`SelectionOverlay(screen, frozen)` — 모니터 하나를 덮는 프레임 없는 항상-위 `Tool` 창.
- `frozen` 은 그 모니터의 물리 픽셀 정지 화면, 창 자체는 논리 좌표(`screen.geometry()`).
- `_to_phys(rect)`: 위젯(논리) → `frozen`(물리) 배율 변환. 고 DPI 대응의 핵심 (`run_selftest` 가 200% 를 검사).
- `paintEvent`: 정지 화면 + 반투명 검정(알파 110) + 선택 영역만 원래 밝기 + `ACCENT` 테두리 + 물리 px 크기 라벨(`_draw_size_label`). 드래그 전에는 십자선과 안내 태그(`_draw_tag`).
- 마우스: 왼쪽 드래그로 선택, 4x4 미만이면 무시하고 다시 대기, 오른쪽 클릭·`Esc`·창 닫기(`Alt+F4`, `closeEvent`) = 취소. `enterEvent` 에서 포커스를 가져와 다중 모니터에서도 `Esc` 가 먹게 함.
- 시그널: `selected(QImage, QPoint)` — 잘라낸 이미지와 선택 영역 좌상단의 **전역 논리 좌표**(핀을 그 자리에 띄우는 데 씀), `canceled()`.

`RegionCaptureSession` — 모든 모니터에 오버레이를 띄우고 첫 결과 하나만 받는다.
- `start()`: 모니터마다 `grab_screen_raw`. 모니터가 없거나 도중에 실패하면 띄운 오버레이를 닫고 예외를 그대로 올린다 (`MainToolbar._try_capture` 가 받는다). `screens_capture_blocked(frozens)` 면 오버레이를 **띄우지 않고** `QTimer.singleShot(0, _emit_blocked)`.
- 설정 창처럼 다른 창을 막는 창(모달)이 열려 있어도 오버레이가 입력을 받도록, 띄운 뒤 `_unblock_from_dialog(*widgets)` 로 그 창에 딸리게 한다 (`setTransientParent`. Qt 는 막는 창에 딸린 창은 막지 않는다). `show()` 전에 부르면 Windows 에서도 딸린 창(owned)이 되므로 뒤에 부른다. 핀이 연 색 고르기처럼 이미 그 핀에 딸린 창이면 그대로 둔다. 서로 부모가 되면 Qt 가 끝없이 돈다. 열려 있는 메뉴는 `_close_menus()` 로 먼저 닫는다 — 가려진 메뉴가 첫 `Esc` 를 가져간다. 스포이트·자도 같다.
- `_emit_blocked()`: `finished(None, None)` 먼저(캡처 상태 해제·창 복구), 그다음 `blocked()`.
- `_on_selected` / `_on_canceled`: `_done` 으로 한 번만 처리 → `_cleanup()` (시그널 막고 모두 `close`) → `finished(img, gpos)` 또는 `finished(None, None)`.
- 모니터를 가로지르는 선택은 불가 (오버레이가 모니터별).

---

## 6. 핀 창: `PinWindow`

- `PinWindow(image, dpr)`: 프레임 없는 항상-위 `Tool` 창, `WA_DeleteOnClose`. 논리 크기 = 픽셀 / `dpr` x `_scale`.
- 드래그 이동, 휠 확대/축소 (x1.1, 0.15~5.0), Ctrl+휠은 투명도 단계(100/80/60/40%), 더블클릭·`Esc` 닫기. 표시 중(`begin_markup`)에는 왼쪽 드래그가 그림이고 핀은 움직이지 않으며, `Esc`는 `end_markup`만 한다.
- 우클릭 메뉴(`build_menu` / `contextMenuEvent`): 글자 복사 하위 메뉴(`build_ocr_mode_menu`: 글자 / 표 (엑셀) / 표 (Markdown) / 수식) / 클립보드에 복사 / 다른 이름으로 저장 / 원본 크기 / 표시 / 스포이트 / 자 / 투명도 / 클릭 통과 / 닫기. `acts["ocr"]` 는 글자 동작이다.
- 표시는 이미지 픽셀 좌표의 `Mark` 목록(낙서·네모·화살표·형광펜·모자이크). 기본 도구는 낙서다. 낙서는 `points`를 따라 그린다. `begin_markup`는 그 핀의 위치와 크기를 바꾸지 않는다. `compose_marks`가 복사·저장용 이미지를 만들고, `copy_ocr`는 `image_for_ocr()`(원본)을 쓴다. `MarkupBar`는 표시를 시작할 때만 뜨는 별도 창이다. `screen_for_rect`가 핀과 가장 넓게 겹치는 화면을 고르고, 겹침이 없으면 가장 가까운 화면을 고른다. `markup_bar_position`이 그 화면의 `availableGeometry` 안에서 핀 바로 아래(아래가 넘치면 위, 둘 다 부족하면 핀 하단)에 둔다. `fit_width`는 한 줄이 화면보다 넓으면 두 줄로 내리고, 필요하면 버튼만 줄인다. 핀을 옮기거나 크기를 바꿀 때, 그리고 편집 중 화면 추가·제거·geometry·availableGeometry·DPI 변화에 다시 붙인다. 도구는 아이콘과 색 견본이고, 견본 옆에 **다른 색**(`QColorDialog`, 항상 위)이 있다.
- 스포이트·자는 `ScreenInspectSession` / `InspectOverlay`. 영역 캡처와 같이 모니터별 정지 화면이고, `physical_point`로 물리 픽셀을 고른다. `screens_capture_blocked`면 오버레이를 띄우지 않는다.
- `set_click_through`: `WindowTransparentForInput` 과 Windows `WS_EX_TRANSPARENT`. 켠 뒤에는 핀으로 끌 수 없고, `MainToolbar.clear_click_through`(트레이·단축키 `clickthrough`)만 끈다.
- `recognize_image(image, mode="text")`: PyWinRT `Windows.Media.Ocr` 단어 상자. `text` 는 `reconstruct_paragraphs`(하드 랩은 잇고 문단은 남김). `table` / `table-md` 는 `table_from_words` → TSV / Markdown. 가져오기 실패·언어 팩 없음은 안내 문장으로 반환(우회 없음). 글자 모드는 `recognize_image(image)` 한 인자로도 동작한다. 예외는 `_log_exc` 로 로그에 남긴다. 끝나지 않은 WinRT `IAsync*` 는 빈 글자로 삼키지 않는다.
- `copy_ocr` 와 `MainToolbar._ocr_current` 는 읽는 동안 `읽는 중…` 토스트(`PinToast`)를 띄운 뒤 결과 문장을 보여 준다. `MainToolbar._show_notice` 는 토스트를 항상 띄운다. 트레이 풍선은 `notify` 가 켜져 있을 때만 함께 띄우고, 그것만으로 끝내지 않는다. 메인 창이 숨겨져 있으면 토스트는 커서 옆에 둔다.
- `math` 는 Windows OCR 보다 먼저 `math_status()` 를 본다. `"ok"` 일 때만 `predict_latex`(로컬 ONNX, CPU). `recognize_image` 는 네트워크를 열지 않는다. 모델 파일은 `math_model_files()` 가 `PINCAPTURE_MATH_DIR`, `CONFIG_DIR/models/formula`, `CONFIG_DIR/math/models`, `app_dir()/math/models` 에서 찾는다. 런타임(`onnxruntime`, `tokenizers`, `numpy`, YAML 토크나이저일 때 `yaml`)은 리터럴 import 가 없고, `CONFIG_DIR/math` 또는 `app_dir()/math` 가 `sys.path` 에 있을 때만 불러온다. 기본 설치 파일에는 넣지 않는다.
- 수식이 없을 때 `copy_ocr("math")` 와 보관함 직접 인식은 `ensure_math_installed` 를 부른다. 설치 창에서 **설치**를 눌러야 `install_math_pack` 이 `MATH_PACK_URL`(GitHub 릴리스의 `PinCapture-Math-<버전>.zip`)을 받는다. 부분 파일은 `CONFIG_DIR/downloads/*.partial` 이고 Range 로 이어받는다. zip SHA-256 과 안의 onnx·`inference.yml` SHA-256 을 확인한 뒤 `math/` 와 `models/formula/` 에 푼다. 설정 창의 **수식 기능 제거**는 `remove_math_component`.
- `closed(self)` → `MainToolbar._on_pin_closed` 가 `_pins` 에서 빼고 `RecentPinStore.remember` (임시 폴더 PNG + 메모리). `reopen_recent_pin` 이 최신 항목을 다시 `_make_pin`.

---

## 7. 보관함: `HistoryEntry` / `PreviewPane`

`write_image(img, path, quality)` — 사용자가 저장하는 그림은 모두 이것으로 쓴다(최근 핀의 임시 PNG 는 `RecentPinStore` 가 따로 쓴다). 저장했으면 빈 문자열, 못 했으면 사람에게 보여 줄 이유(대부분 Windows 의 오류 문장)를 돌려주고, 쓰다 만 파일은 지운다. `QImage.save(경로)` 는 마지막 부분을 쓰지 못해도 `True` 를 돌려줘서, 디스크가 꽉 차면 빈 파일을 두고 성공이라고 한다.

`HistoryEntry(image=None, path=None, when=None)` — 캡처 1건. 순서는 `when`(초)으로 정한다. 보여 줄 현지 시각 `ts` 는 서머타임이 끝날 때 한 시간 되돌아가서 순서에 쓰지 않는다.
- 메모리 이미지(`_image`) 또는 파일 경로(`path`) 중 하나 이상. 방금 찍은 캡처는 저장했어도 `image` 를 함께 가지고, 다음 캡처 때 `_release_saved_images()` 가 놓아준다(화면의 핀과 같이 쓰는 원본과 파일이 없어진 것은 빼고). 저장 폴더에서 읽어 온 항목은 `path` 만.
- `full_image()`: 메모리 이미지 또는 파일을 매번 읽음.
- `file()`: 저장한 파일. 저장하지 않았거나 지금 그 파일이 없으면 빈 문자열.
- `thumbnail()`: 폭 `THUMB_W`(168) 썸네일을 한 번만 만들어 캐시(`_thumb`). 파일은 `QImageReader.setScaledSize` 로 작게 읽고, 읽을 수 없으면 빈 `QPixmap`. 아직 안 만들었으면 `_thumb` 가 `None`.
- `label()`: 오늘이면 `HH:MM:SS`, 아니면 `MM/DD HH:MM` + 크기(파일을 아직 안 읽었으면 없음). 사용자가 붙인 이름이면(`AUTO_NAME` 이 아니면) 그 이름도.

`PreviewPane` — 어두운 배경에 현재 항목을 비율 유지로 표시, 원본보다 크게 늘리지 않음. 캡처가 없으면 지금 쓸 수 있는 캡처 단축키를 보여 준다 (`set_hotkeys`, `_update_tooltips()` 가 부른다). 그림을 끌면 `dragged`.

`CaptureList` — `QListWidget` 에 신호 둘을 더한 것. 항목을 끌면 `dragged`, 그려질 때마다 `painted`.

---

## 8. 전역 단축키: `HotkeyManager`

Win32 `RegisterHotKey` 로 조합을 등록하고 `WM_HOTKEY` 를 받는다. 등록한 조합은 앞에 있는 앱에 전달되지 않는다. 다른 프로그램이 먼저 등록해 둔 조합(오류 1409)만 키보드 훅으로 그보다 먼저 받는다. 두 길 모두 어떤 키가 눌려 있는지는 Windows 가 판단한다 (0.10.4 까지 쓴 pynput 은 눌린 키를 따로 기억해서, 잠금 화면에서 뗀 Ctrl·Alt 가 남으면 글자 하나로 캡처가 떴다).

- 표기 (파일 앞쪽 "단축키 표기"): `parse_hotkey` 가 `<ctrl>+<alt>+a` 나 `Ctrl+Alt+A` 를 `(수식키 비트, 가상 키 번호)` 로 바꾼다. 쓸 수 없으면 이유를 담아 `ValueError`. `normalize_hotkey` 는 설정 파일 표기, `hotkey_label` 은 화면 표기. 기호 키는 지금 자판에서 찾고(`VkKeyScanW`), `<alt_gr>` 은 Alt 로 읽는다.
- `_HotkeyWindow`: 메시지만 받는 보이지 않는 창(message-only). 등록은 창을 만든 스레드에서만 되므로 메인 스레드에서 만들고, Qt 이벤트 루프가 꺼낸 `WM_HOTKEY` 가 `_hotkey_wndproc` 로 온다. 메인 창의 HWND 를 쓰지 않아서 창을 숨겨도, offscreen 시험에서도 온다. `take_over(조합 표)` 가 훅을 켜고 `close()` 가 걷는다.
- `_HotkeyHook`: 1409 가 난 조합이 있을 때만 도는 `WH_KEYBOARD_LL` 훅. 등록된 단축키보다 먼저 불리므로, 그 조합이면 `1` 을 돌려주어 아무에게도 넘기지 않고 `_HotkeyWindow` 에 `WM_HOTKEY` 를 부친다. 그 뒤는 등록한 단축키와 같은 길이다.
  - 훅이 답할 때까지 PC 전체의 키 입력이 기다린다. 그래서 전용 스레드에서 돌고, 콜백에서는 판정과 부치기만 한다. 여기에 다른 일을 더하지 않는다.
  - 늦게 답하면 Windows 가 알리지 않고 훅을 없앤다. 그래서 30초마다(`REFRESH_MS`) 새로 건다. 새 훅을 걸고, 옛 훅의 답을 기다리는 키에 답한 뒤(`PeekMessageW`) 옛 훅을 없앤다. 바로 없애면 그 순간의 키가 먼저 등록한 프로그램으로 간다.
  - 가로챈 뒤에는 뜻 없는 키(`0xFF`)를 하나 보낸다. 안 그러면 앞의 앱에는 Alt 나 Win 만 눌렀다 뗀 것으로 보여 메뉴가 열린다.
  - 안 되는 곳: 관리자 권한 창이 앞에 있을 때(훅이 불리지 않아 먼저 등록한 쪽이 받음), `Win+L`·`Ctrl+Alt+Delete`(`_HOTKEY_SYSTEM_ONLY`), 잠금 화면, 자기 훅으로 키를 먼저 가져가는 프로그램.
- `_HotkeyFilter`: 가로챌지 정하는 부분만 떼어 낸 것이라 어디서나 시험할 수 있다. 수식키는 기억하지 않고 누를 때마다 `GetAsyncKeyState` 로 묻는다. 기억하는 것은 가로챈 키가 아직 눌려 있는지뿐이고, 그것도 `REPEAT_MS` 가 지나면 버린다.
- `restart(hotkeys)`: `stop()` → 겹친 조합을 빼고(`iter_hotkey_bindings`, 먼저 나온 모드가 이김) 하나씩 `MOD_NOREPEAT` 로 등록. 하나가 실패해도 나머지는 등록한다.
- `shared`: 다른 프로그램과 겹쳐서 훅으로 받는 모드. 쓰는 사람이 할 일은 없으므로 설정 창 아래에만 적는다(`hotkey_shared_text`).
- `failed`: 모드 → 쓸 수 없는 이유. 형식이 틀렸거나, 핀캡처 안에서 겹치거나, 1409 인데 훅으로도 받을 수 없는 경우 등. `hotkey_failure_text` 가 이유별로 묶고, 시작할 때의 알림(`announce_hotkey_failures`)·설정 창·빠른 안내·툴팁이 보여 준다.
- `available`: 하나라도 되거나 모두 비워 뒀으면 `True`. `error` 는 로그와 `--selftest` 출력용 요약. Windows 가 아니면 `available=False` 이고 앱은 계속 동작한다.
- `triggered(str)` 은 큐 연결. 창 프로시저 안에서 바로 캡처를 시작하지 않게 하기 위함.
- 프로그램이 만든 키 입력에도 반응하므로 실제 키로 시험할 수 있다 (`tests/test_hotkeys.py`).

---

## 9. 작업 표시줄 식별 (Windows)과 `force_foreground`

목적: 작업 표시줄에 고정했을 때 `pythonw.exe`(파이썬 아이콘) 대신 핀캡처가 고정되게 하기.

| 이름 | 내용 |
|---|---|
| `app_icon_path()` | EXE 면 EXE 자신, 소스면 `~/.pincapture/pincapture.ico` (없을 때만 `make_app_icon` 으로 생성) |
| `relaunch_command()` | `launch_argv()` 를 한 줄 명령으로 |
| `_GUID`, `_PROPERTYKEY`, `_PROPVARIANT`, `_IID_IPropertyStore`, `_FMTID_AppUserModel`, `_PKEY` | `System.AppUserModel.*` 속성용 ctypes 정의 |
| `_special_folder(name)` | `SHGetFolderPathW` (Desktop/Startup/Programs). 폴더가 없으면 만듦 |
| `_com_method`, `_propstore_set(ps, props)` | `IPropertyStore` vtable 직접 호출 (2 Release, 6 SetValue, 7 Commit), `VT_LPWSTR` 값 기록 |
| `write_shortcut(lnk, argv, folder, icon)` | `.lnk` 를 쓰고 그 안에 `System.AppUserModel.ID` 도 넣음 (10절) |
| `set_window_taskbar_identity(hwnd)` | 메인 창에 ID + `RelaunchCommand` + `RelaunchDisplayNameResource` + `RelaunchIconResource`. `main()` 이 **창을 보이기 전에** 호출 |

프로세스 자체의 ID 는 `main()` 이 `SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)` 로 설정. 설치 프로그램 바로가기의 `AppUserModelID` 와 같아야 한다.

`force_foreground(hwnd)` — Windows 의 전경 잠금을 단계적으로 우회:
1. 움직임도 버튼도 없는 마우스 입력을 하나 보내고(`mouse_event`, 마지막 입력을 넣은 프로세스에는 전환이 허용됨) `SetForegroundWindow`. 등록한 단축키는 Windows 가 전환 권한을 주지만, 훅으로 받은 키는 주지 않는다
2. 전경 창 입력 스레드에 `AttachThreadInput` 후 전환
3. 그래도 안 되면 TOPMOST 켰다 끄기 (맨 앞에만 두고 로그 기록)

Alt 키를 대신 눌러 주는 방법은 쓰지 않는다. 다른 앱에 Alt 가 들어가고, 등록한 단축키로도 읽힌다.

받은 창을 Windows 파일 창이 막고 있으면(`IsWindowEnabled` 가 거짓) 그 창 대신 파일 창을 앞으로 보낸다 (`GetLastActivePopup`). 막힌 창은 전경이 되지 못한다.

Qt 플랫폼이 `windows` 가 아니면(offscreen 등) 바로 `False` — `winId()` 가 실제 HWND 가 아니기 때문. Windows 가 아니면 `set_window_taskbar_identity` 와 `force_foreground` 는 `False` 를 돌려주는 대체 구현.

---

## 10. 바로가기: `create_shortcut(where)`

- `where`: `Desktop` | `Startup` | `Programs`. 이름은 항상 `핀캡처.lnk` (설치 프로그램과 같은 이름 → 제거 시 `[UninstallDelete]` 가 함께 지움).
- `write_shortcut` 이 앱 안에서 Windows 셸 개체(`IShellLinkW` → `IPersistFile::Save`)로 쓴다. PowerShell 을 포함해 다른 프로그램을 띄우지 않는다. 숨긴 `powershell -EncodedCommand` 는 악성 코드가 흔히 쓰는 모습이라 보안 프로그램이 의심하거나 막는다.
- COM 은 Qt 의 `windows` 플랫폼이 이미 초기화해 두었다. offscreen 으로 도는 시험은 `CoInitialize` 를 직접 부른다.
- 대상·인수는 `launch_argv()`, 시작 위치는 `app_dir()`. `Startup` 은 `--tray` 를 붙임.
- `Desktop`/`Startup` 을 만들 때 `Programs`(시작 메뉴)도 함께 갱신 — Windows 가 작업 표시줄 고정 때 AppID 가 같은 시작 메뉴 바로가기를 찾기 때문.
- 결과는 `(성공 여부, 메시지)`. 못 만들었으면 메시지 둘째 줄이 Windows 의 오류 문장이다.

자동 실행은 시작 프로그램 폴더의 `핀캡처.lnk` 가 있는지로 정해진다. 설정 파일에는 적지 않는다.

- Windows 설정과 작업 관리자는 바로가기를 두고 `HKCU\…\Explorer\StartupApproved\StartupFolder`(`_STARTUP_OFF_KEY`)의 `핀캡처.lnk` 값에 표시한다. 첫 바이트가 홀수면 꺼 둔 것이고 값이 없으면 켜 둔 것이다. Microsoft 문서에는 없는 형식이라, 읽을 수 없으면 켜 둔 것으로 본다.
- `startup_enabled()`: 바로가기가 있고 꺼 둔 표시가 없으면 참.
- `set_startup(on)`: 켤 때는 `create_shortcut("Startup")` 뒤에 꺼 둔 표시를 지운다. 끌 때는 시작 프로그램 것만 지운다. 결과는 `(성공 여부, 메시지)`.
- 설치 프로그램은 업데이트할 때 자동 실행 칸을 지금 상태로 맞춘다(`PinCapture.iss` 의 `CurPageChanged`). Inno Setup 은 지난번 선택을 기억하므로, 그대로 두면 앱에서 끈 것이 다시 켜진다.

---

## 11. 설정 창: `SettingsDialog` / 안내·정보

- `ScrollDialog`: 아래 세 창의 뼈대. 내용(`body`)은 스크롤 영역에 있고 단추 줄(`bottom`)은 그 밖에 있어 늘 보인다. 열릴 때 `_fit()` 이 글이 잘리지 않는 높이를 재고, 화면보다 길면 화면에 맞춘다. 그냥 두면 화면이 낮은 노트북에서 단추가 화면 밖으로 나간다. 스크롤하다가 지나간 칸의 값이 바뀌지 않게, 눌러서 고른 `QComboBox`·`QSpinBox` 만 휠을 받는다.
- `WelcomeDialog(cfg, hotkey_failed=…)`: 단축키(`hotkey_label` 로 `Ctrl+Alt+A` 처럼 표시)와 핀 사용법. 쓸 수 없는 단축키가 있으면 그 위에 이유를 적는다. "자세한 사용법" 은 `open_doc("사용법.txt")`. 후원 버튼은 없다.
- `AboutDialog`: 버전, `APP_PUBLISHER` / `APP_PUBLISHER_EN`, 라이선스 요약, `open_doc("THIRD_PARTY_NOTICES.txt")`, `open_kofi()` (`KOFI_URL` = `https://ko-fi.com/chamomilegrey`).
- `open_doc(name)`: 함께 설치되는 문서를 연다. 설치본은 프로그램 폴더, 소스 실행은 `installer/docs`. 열지 못하면 있어야 할 곳을 알려 준다.
- `prepare_config()` / `should_auto_welcome()`: 첫 실행에만 안내를 자동으로 연다. `--tray` 이고 트레이가 있으면 열지 않는다.
- `SettingsDialog(cfg, hotkey_ok, parent, hotkey_failed, hotkey_shared)`: 왼쪽 "저장"(폴더·접두어·형식·JPG 품질)과 "시작과 바로가기", 오른쪽 "캡처할 때"(체크박스 7개, 키와 1:1)와 "수식", 아래 "전역 단축키"(모드별 입력칸, 기본값 복원, 쓸 수 없는 단축키와 이유 — 그 칸은 테두리가 붉다, 겹치지만 먼저 받는 단축키).
- `_accept()`: `normalize_hotkey` 로 단축키를 검사하고 설정 파일 표기로 맞춤 → 통과하면 **`cfg` 사전을 그 자리에서 수정**하고 `accept()`. 취소하면 `cfg` 는 그대로. 자동 실행은 칸이 바뀌었을 때만 `set_startup` 을 부르고, 안 되면 이유를 보여 주고 창을 닫지 않는다.
- 저장과 단축키 재등록은 호출한 쪽(`MainToolbar.open_settings`)이 한다.

---

## 12. 메인 창: `MainToolbar`

`ToolButton` 은 캡처 버튼용 `QToolButton` (아이콘 위·글자 아래, 80×48). `IconToolButton` 은 같은 줄 오른쪽의 아이콘만 있는 버튼(40×40)이다.

### 12.1 생성 (`__init__(cfg, server)`)

1. `server.newConnection` → `_on_singleton_msg` 연결 (시험·`--selftest` 는 `server=None`).
2. 소스 실행이면 `_script_mtime` 기록 (파일 갱신 감지용).
3. 상태: `_capturing`, `_was_visible`, `_pins`, `_session`, `_tray`, `_toast_shown`, `history`, `_cur_img`.
4. `_scan_existing_files()`: 저장 폴더의 최신 60개를 `path` 만 가진 `HistoryEntry` 로.
5. 창 크기 복원 → `_build_ui()` → 트레이가 있으면 `_build_tray()`.
6. `HotkeyManager` 생성·`restart(cfg["hotkeys"])` → `_update_tooltips()`.
7. Windows: 400 ms 타이머 `_track_foreground` (창 캡처용으로 직전에 쓰던 프로그램 창 `_last_ext_hwnd` 기억).
8. 위치 복원 + `_clamp_to_screen()` → `populate()`.

### 12.2 UI (`_build_ui`)

- 위: 한 줄 헤더(앱 이름, `btn_help`, `btn_about`, `btn_settings`). 그 아래 캡처 줄. 왼쪽부터 `캡처` 제목, `btn_region`, `btn_window`, `btn_full`, 구분선, `btn_pin`, 여백, 구분선, `btn_markup`, `btn_eyedropper`, `btn_ruler`, `btn_ocr`, `btn_reopen`. 아이콘 버튼은 툴팁에 이름과 단축키를 적고, 글자 복사(`btn_ocr`)만 단축키가 없다.
- 회색 구분선(`_divider`) 아래가 보관함. `보관함` 제목은 동작 버튼과 같은 줄이다 (`b_copy`, `b_save`, `b_pin_sel`, `b_folder`, 오른쪽 `b_remove`). 두 구역 제목은 `SECTION_TITLE_QSS` 를 같이 쓴다.
- 아래: `QSplitter(preview, listw)`. `listw` 너비는 `THUMB_W + 48` 로 고정(한 열). 미리보기가 남는 폭을 가져간다. `ExtendedSelection`(Ctrl/Shift 다중 선택). 항목이나 미리보기를 끌면 `_drag`, 우클릭하면 `build_library_menu`.
- `QShortcut` 4개 (`WidgetWithChildrenShortcut`): `Copy` → `_copy_selected`, `F2` → `_rename_selected`, `Delete` → `_remove_selected`, `SelectAll` → `listw.selectAll` (리스트 기본 Ctrl+C 텍스트 복사를 덮어씀).
- 맨 아래 `info` 라벨 (`_refresh_info`). 캡처가 없으면 저장 폴더, 자동 저장이 꺼져 있으면 저장하지 않는다는 말.
- 스타일시트는 `_build_ui`, `ToolButton`, `IconToolButton`, `_header_btn` 에 직접 있음. 간격은 8px 격자(바깥 여백 16).
- `_update_tooltips()`: 캡처·아이콘 버튼 툴팁에 이름·설명·현재 단축키를 항상 남긴다. 그리기·글자 복사·최근 핀은 조건이 없을 때 그 아래에 이유를 붙인다. `_sync_pin_tools()`: 다섯 아이콘은 항상 켠다. 끄면 클릭이 슬롯까지 가지 않는다. `_markup_current` 는 `start_pin_markup` 과 같다(버튼·`Ctrl+Alt+M`). 이미 떠 있는 핀을 옮기거나 키우지 않고 그 창에서 그린다. 고른 캡처와 같은 핀(`cacheKey` 또는 `image_signature`, ARGB 전체 픽셀 SHA-256)이 있으면 그 핀이고, 없으면 맨 앞 핀이다. 그때는 테두리를 잠깐 굵게 하고 맨 앞 핀에 그린다고 알려 준다. 맨 앞은 숨기거나 최소화하지 않은 핀 중 가장 최근에 만들거나, 누르거나, 활성화한 핀이다. 다른 핀의 표시는 먼저 끝낸다. 핀을 숨기거나 최소화하거나 없애면 도구 창도 닫는다. 핀이 하나도 없을 때만 고른 캡처로 새 핀을 만든다. 낙서와 자는 Shift 로 0·45·90°에 붙인다. 메인 창이 앞에 있으면 `_present_pin` 으로 핀을 먼저 앞으로 가져온 뒤 표시를 시작하고, 클릭이 끝난 뒤 `_present_pin_soon` 으로 한 번 더 가져온다. `btn_ocr` 왼쪽 클릭은 글자 모드(`clicked` 의 bool 을 모드로 받지 않음). 읽는 중에 다시 누르면 `읽는 중…` 토스트. 우클릭은 `build_ocr_mode_menu` 와 같은 목록이다. 아이콘 전용이고 붙박이 메뉴는 없다. 스포이트·자는 이미 고르는 중이면 토스트만 하고, 예외나 모니터 없음은 안내한 뒤 `_capturing` 을 푼다.

### 12.3 트레이와 창 동작

- `_build_tray()` / `_tray_menu()`: 창 열기·숨기기 / 캡처 4종 / 최근 핀 다시 열기·클릭 통과 해제 / 빠른 안내·설정·정보·후원하기 / 다시 시작 / 종료. 메뉴가 열릴 때마다 `_sync_tray_labels` 가 이름 옆의 단축키를 지금 것으로 맞춘다. `_usable_hotkey(mode)` 는 정하지 않았거나 등록하지 못한 단축키면 빈 문자열이라, 안 되는 키를 알려 주지 않는다 (첫 화면, 핀 안내도 같다). 후원하기는 `open_kofi()` 만 호출한다. 클릭·더블클릭(`_on_tray_activated`) = `_toggle_window`. `QSystemTrayIcon.isSystemTrayAvailable()` 가 거짓이면(offscreen) `_tray` 는 `None` — 트레이를 쓰는 코드는 `None` 을 확인할 것. 메뉴 구성은 `_tray_menu()` 로 트레이 없이도 만들 수 있다.
- `closeEvent`: 트레이가 있으면 닫지 않고 숨김 + 첫 번째만 안내 알림. 없으면 `quit_app()`.
- `keyPressEvent`: `Esc` = 숨김 (트레이가 있을 때).
- `_bring_to_front(_retry=3)`: `show` → `raise_` → 이 창을 막는 창(설정 등)이 열려 있으면 그 창을 다시 앞에 → Windows 면 `force_foreground`, 실패 시 150 ms 뒤 재시도 → 그래도 안 되거나 Windows 가 아니면 `activateWindow`. 메인 창이 설정 창을 가리면 둘 다 누를 수 없게 된다.
- `_save_geometry()`: 위치·크기를 `cfg` 에 넣고 `save_config`.

### 12.4 중복 실행 수신

- `_on_singleton_msg()`: 대기 중인 연결 하나를 읽어(`waitForReadyRead(300)`) 명령 처리 — 18절 표.
- `_release_singleton()`: 서버 닫고 `QLocalServer.removeServer(SINGLETON_NAME)`. 다시 시작 전에 불러야 새 프로세스가 같은 이름으로 listen 가능.

### 12.5 캡처 파이프라인

```
_on_hotkey / 버튼 / 트레이 / --region 등
  → capture(mode)              # _capturing 이면 무시, 필요하면 hide() (_hide_for_capture), 타이머
    → _try_capture(...)        # 아래 단계에서 예외가 나면 _abort_capture() 로 정리하고 안내
      → _run_region(pin) | _run_window() | _run_full()
        → _finish(img, gpos, pin)   # 반드시 정확히 한 번
           (차단이면 _finish(None, None) 후 _capture_blocked())
```

| 모드 | 실행 함수 | 지연 | 이미지 출처 | 차단 판정 | 핀 위치 `gpos` | 저장 여부 |
|---|---|---|---|---|---|---|
| `region` | `_run_region(pin=False)` | 30 ms, 창을 숨겼으면 220 ms | `RegionCaptureSession` | 모든 모니터 정지 화면이 순검정 | 선택 영역 좌상단 | `autosave` |
| `pin` | `_run_region(pin=True)` | 같음 | 같음 | 같음 | 같음 | `pin_autosave` |
| `window` | `_run_window()` | 최소 150 ms | `capture_active_window(_last_ext_hwnd)`. 찍을 창이 없으면 안내(`_show_notice`) | 결과가 순검정 **이고** 모든 모니터도 순검정 (정말 검은 창은 그대로 캡처) | 없음 → 모니터 가운데 | `autosave` |
| `full` | `_run_full()` | 30/220 ms | `grab_screen_raw(screen_under_cursor())` | 이 모니터가 순검정일 때만 전체 확인 | 모니터 좌상단 | `autosave` |

`_hide_for_capture()`: 떠 있는 안내(`PinToast`, 핀의 것도)를 닫고, `hide_during_capture` 면 메인 창을 숨기고 지연을 돌려준다(창을 숨겼으면 220 ms, 안내만 닫았으면 60 ms, 아니면 30 ms). 이 창을 막는 창(설정 등)이 열려 있으면 숨기지 않는다 — 다시 보일 때 그 창 앞으로 나와 가린다.

`_finish(img, gpos, pin)`:
1. `_session = None`, `_capturing = False`.
2. `img` 가 없으면(취소·차단·창 못 찾음) 창만 원래대로 보이고 끝.
3. 핀 여부 `pin or pin_after_capture`, 저장 여부(위 표) → `_save_image` → `clipboard` 면 복사 → 핀이면 `_make_pin(img, gpos)`.
4. `HistoryEntry(image=img, path=path)` 를 `history` 맨 앞에 넣고 `add_entry` → `_trim_history()` (최대 150).
5. 일반 캡처이고 `show_viewer_after_capture` 면 `_bring_to_front()`, 아니면 이전 표시 상태 복구.
6. 저장에 실패했으면 `_show_notice` 로 이유와 "보관함에는 있지만 핀캡처를 끄면 사라져요"를 알린다 (`notify` 와 상관없이). 아니면 `_notify(path)` (트레이 알림). `PINCAP_TEST_AUTOEXIT` 면 `SAVED:<경로>` 출력 후 종료.

`_try_capture(step, ...)` / `_abort_capture()`: 화면을 찍거나 결과를 처리하다 예외가 나면 로그에 남기고, 상태(`_session`, `_capturing`)를 풀고, 남은 오버레이를 닫고, 숨긴 창을 되돌린 뒤 토스트로 알린다. 오버레이에서 결과가 나올 때(`finished`)도 `_try_capture` 를 거친다. 스포이트·자(`_run_inspect`)도 실패하면 `_abort_capture()` 를 쓴다.

`_capture_blocked()`: 로그 기록, 트레이 경고 알림, 비모달·항상-위 `QMessageBox` (`_blocked_box`, 한 번 만들어 재사용)로 원인과 해결 순서(문서 뷰어 닫기 → 그 사이트 브라우저 창 닫기 → 재부팅·제거) 안내. "다시 시작" 버튼은 일부러 없음 — 주입기가 도는 동안 핀캡처를 다시 켜도 수 초 안에 다시 주입된다 (2026-10-26 실사례).

그 밖: `_save_image(img)` (폴더 생성, 같은 이름이면 `_1`, `_2`…, JPG 는 RGB32 로 변환. `(경로, 못 저장한 이유)` 가운데 하나만 채워 돌려줌), `_make_pin(img, gpos)` (`gpos` 가 없으면 모니터 가운데), `_notify(path)`.

### 12.6 보관함과 다중 선택

**규칙: `history[i]` 와 `listw` 의 `i` 번째 항목은 항상 같은 캡처.** 넣고 빼는 코드는 둘을 함께 바꾼다.

| 이름 | 내용 |
|---|---|
| `_scan_existing_files()` | 저장 폴더 `*.png`/`*.jpg`/`*.jpeg` 최신 60개. 읽을 수 없는 파일은 그것만 뺀다 |
| `_reload_library()` | 저장 폴더가 바뀌면 다시 읽는다. 저장하지 않은 캡처는 남긴다 |
| `_trim_history(limit=150)` | 넘치면 뒤에서부터 제거 |
| `populate()` / `add_entry(entry)` / `_make_item(e)` | 리스트 전체 다시 채우기 / 맨 앞에 하나 추가 / 항목 생성. 파일로만 있는 캡처는 그림을 읽지 않고 빈칸으로 둔다 |
| `_read_next_thumbnail()` / `_refresh_item(e)` | 목록이 그려질 때마다, 보이는 빈칸 가운데 하나를 읽는다. 창이 숨어 있으면 아무것도 읽지 않는다 / 항목의 그림과 이름을 다시 쓴다 |
| `_select_only(row)` | 그 행만 선택하고 현재 항목으로 (다중 선택 모드에서 `setCurrentRow` 가 기존 선택을 안 지우는 문제 대응) |
| `_current_entry()` / `_selected_rows()` / `_selected_entries()` | 현재 항목 / 선택 행(없으면 현재 행) / 선택 항목 |
| `_on_row_changed(row)` / `_refresh_info()` | 미리보기 갱신 / 아래 정보 줄·제거 버튼 개수 |
| `_as_files(entries, folder)` | 캡처마다 파일 하나. 저장 안 된 캡처는 `folder` 에 임시 PNG 로 쓴다. 쓰지 못한 것은 빠지고, 부른 쪽이 몇 개인지 알린다 |
| `_copy_selected()` | 1개 = 이미지, 여러 개 = 파일 URL 묶음 + 첫 장 이미지. 임시 PNG 는 `COPIES_DIR`(`~/.pincapture/clipboard/`). `clear_copies()` 가 복사할 때마다, 앱이 켜질 때와 끝날 때(`clear_copies_at_exit`) 비운다 |
| `_drag(entries)` | 파일 URL 묶음을 `QDrag` 로. `CopyAction` 만 허락해서 탐색기가 원래 파일을 옮기지 않는다. 임시 PNG 는 `DRAGGED_DIR`(`~/.pincapture/dragged/`). 받은 프로그램이 나중에 읽기도 해서, 앱이 켜질 때와 끝날 때만 비운다 |
| `build_library_menu()` | 우클릭 메뉴와, 메뉴 항목마다 부를 함수. 목록에서는 고른 캡처 모두, 미리보기에서는 크게 보이는 하나에 적용한다. 메뉴가 열린 동안 새로 찍어서 선택이 바뀌었으면 아무것도 하지 않는다 |
| `_show_selected_in_folder()` | 폴더를 탐색기로 열고 그 파일들을 골라 둔다(`show_in_folder`, `SHOpenFolderAndSelectItems`). 탐색기는 처음 보여 주는 폴더에서는 아무것도 골라 주지 않아서(`explorer /select` 도 같다), 탐색기가 앞에 떠 있으면 0.5초 뒤에 한 번 더 부탁한다 |
| `_rename_selected()` | 확장자는 두고 파일 이름만 바꾼다(`rename_file`). 있는 파일은 덮어쓰지 않고, 못 바꾸면 이유를 알리고 다시 묻는다 |
| `_trash_selected()` | 파일을 휴지통으로 보내고(`QFile.moveToTrash`) 목록에서도 뺀다. 저장 안 된 캡처는 그대로 둔다. 휴지통이 없는 곳이면 지우지 않고 실패한다 |
| `_save_selected_as()` | 1개 = 파일 대화상자, 여러 개 = 폴더 선택 후 파일 복사(메모리 캡처는 PNG) |
| `_pin_selected()` | 모두 핀, 32px 씩 계단식 배치 |
| `_open_folder()` | 저장 폴더 열기 (없으면 생성). 안 열리면 알린다 |
| `_remove_selected()` | 목록에서만 제거, **파일은 지우지 않음** |

### 12.7 종료와 다시 시작

- `quit_app()`: `_save_geometry` → `hotkeys.stop` → `_release_singleton` → 트레이 숨김 → `_exit_now()`.
- `restart_app()`: 위와 같이 정리 → `launch_argv()` 로 새 프로세스(`cwd=app_dir()`, `PINCAP_REEXEC` 제거, EXE 면 `PYINSTALLER_RESET_ENVIRONMENT=1`) → `_exit_now()`.
- `_exit_now()`: 핀 창을 모두 닫고 `QApplication.instance().exit(0)`. `QApplication.quit()` 는 Qt 6 에서 취소 가능한 요청이라, 메인 창이 닫기를 거부(트레이로 숨김)하고 핀 창이 남아 있으면 무시되어 트레이도 단축키도 없는 유령 프로세스가 남았다 (v0.6.0 에서 수정, 회귀 시험 `tests/test_process.py::test_quit_really_exits_with_pins_on_screen`).

### 12.8 설정 열기

`open_settings()`: 실패했거나 겹친 단축키가 있으면 먼저 다시 등록해 봄(그사이 다른 프로그램이 놓았을 수 있음) → `SettingsDialog(…).exec()` → OK 면 `save_config` → `_restart_hotkeys()`(다시 등록, 핀 안내·툴팁 갱신) → 저장 폴더가 바뀌었으면 `_reload_library()` → `announce_hotkey_failures()` → 설정을 저장하지 못했으면 이유를 알림.

---

## 13. 자가 점검: `run_selftest()`

- 현재 폴더의 `selftest_out/` 에 `main.png`, `settings.png`, `welcome.png`, `about.png`, `pin.png`, `overlay.png` 저장 (더미 캡처 3개, 더미 정지 화면).
- 오버레이 좌표 변환과 200% DPI 변환(`dpi_mapping_ok` / `dpi_mapping_FAIL`)을 출력.
- 단축키 상태(`available`, `listener_alive`, `shared`, `error`), 버전, `FROZEN`, `launch_argv`, `relaunch_command`, `app_dir`, 아이콘 경로를 출력.
- 쓰는 곳: `installer/build.py` 의 빌드 후 연기 시험(EXE, offscreen), `tests/test_process.py`, `docs/images/` 스크린샷.
- 주의: 종료 코드는 렌더링이 끝나면 항상 0 (`dpi_mapping_FAIL` 이어도). `MainToolbar(cfg)` 를 실제로 만들므로 단축키를 잠깐 실제 등록하고(핀캡처가 켜져 있으면 모두 겹쳐서 훅으로 받는다), 홈을 격리하지 않으면 실제 설정 파일을 읽는다.
- 스크린샷 다시 만들기: offscreen 은 글꼴이 없어 글자가 안 나오므로 실제 Windows 화면에서, 격리된 홈과 중립 저장 폴더(예: `C:\Users\<사용자>\Pictures\PinCapture`)로 실행 — 설정 창 그림에 경로가 찍힌다. 켜 둔 핀캡처는 먼저 종료한다 (겹친 단축키 안내가 찍힌다).

---

## 14. 종료 요청: `_send_quit_to_running()`

1. `QLocalSocket` 으로 `SINGLETON_NAME` 에 연결 (1초). 실패 = 실행 중 아님 → 0.
2. `quit` 전송.
3. Windows: 100 ms 마다 `OpenMutexW(APP_MUTEX_NAME)` — 열리지 않으면 종료 확인 → 0. 10초 넘으면 1.

---

## 15. 진입점: `main()`

1. `argparse` — `--selftest --region --window --full --pin --tray --quit --version`. `parse_known_args` 라 모르는 인수(옛 바로가기의 낡은 경로 등)는 로그만 남기고 무시.
2. Windows 가 아니고 `DISPLAY` 가 없으면 `--selftest` 를 offscreen 으로.
3. Windows: `SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)`.
4. `QApplication` 생성, `setQuitOnLastWindowClosed(False)` (트레이 상주).
5. `--selftest` → `run_selftest()`, `--quit` → `_send_quit_to_running()` (여기서 끝, 설정 파일·뮤텍스 안 건드림).
6. 단일 인스턴스 확인: `SINGLETON_NAME` 에 300 ms 안에 연결되면 `show`/`tray` 를 보내고 종료 코드 0 (`show` 전에는 `AllowSetForegroundWindow(ASFW_ANY)`).
7. 아니면 `removeServer`(비정상 종료 잔여물) → `QLocalServer` + `UserAccessOption` → `listen`.
8. Windows: `CreateMutexW(APP_MUTEX_NAME)` 를 `_APP_MUTEX` 에 보관 (프로세스가 끝나면 OS 가 해제).
9. `clear_copies()`, `aboutToQuit` → `clear_copies_at_exit` (12.6절의 임시 PNG, 두 폴더 모두). 단일 인스턴스 확인보다 앞에 두면 실행 중인 앱이 클립보드에 올려 둔 파일을 지운다.
10. `keep_broken_config()` → `prepare_config()`. 이것도 단일 인스턴스 확인 뒤에 둔다. 곧 끝날 두 번째 실행이 설정 파일을 바꾸면 사용자에게 알릴 수 없다.
11. `MainToolbar(cfg, server)` → `set_window_taskbar_identity` → `--tray` 가 아니거나 트레이가 없으면 `show()`. 첫 실행이면 빠른 안내, 아니면 800 ms 뒤 읽을 수 없던 설정 파일 안내나 `announce_hotkey_failures()`.
12. `--region` 등 캡처 플래그가 있으면 600 ms 뒤 한 번 (첫 번째 플래그만).
13. `PINCAP_TEST_RESTART` 면 1.5초 뒤 `restart_app` → `app.exec()`.

---

## 16. 시퀀스: 영역 캡처

```mermaid
sequenceDiagram
    autonumber
    actor U as 사용자
    participant HK as HotkeyManager (WM_HOTKEY 창)
    participant TB as MainToolbar
    participant RS as RegionCaptureSession
    participant OV as SelectionOverlay (모니터마다)
    U->>HK: Ctrl+Alt+A
    HK-->>TB: triggered("region"), 큐 연결
    TB->>TB: _on_hotkey → capture("region")<br/>_capturing=True, 설정이면 hide()
    Note over TB: QTimer 30 ms (숨겼으면 220 ms)
    TB->>RS: _run_region(pin=False)<br/>finished→_finish, blocked→_capture_blocked
    RS->>RS: start() 에서 모니터마다 grab_screen_raw
    alt screens_capture_blocked 가 True
        RS-->>TB: finished(None, None) → _finish 가 창 복구
        RS-->>TB: blocked → _capture_blocked 안내 창 (오버레이 없음)
    else 정상
        RS->>OV: 정지 화면으로 show()
        U->>OV: 드래그 후 놓기
        OV->>OV: _to_phys 로 물리 좌표 변환, frozen.copy
        OV-->>RS: selected(QImage, 전역 좌표)
        RS->>OV: _cleanup 으로 모두 close
        RS-->>TB: finished(img, gpos)
        TB->>TB: _finish: _save_image, 클립보드, 핀이면 _make_pin<br/>HistoryEntry 추가, _bring_to_front, _notify
    end
    Note over U,OV: Esc, 우클릭, 창 닫기(Alt+F4)면 canceled → finished(None, None) → 창만 복구
```

---

## 17. 시퀀스: 설치 프로그램 업그레이드 (`--quit`)

제거 때도 같은 `CloseRunningApp` 이 `usAppMutexCheck` 단계에서 돈다 (실패하면 제거 중단).

```mermaid
sequenceDiagram
    autonumber
    participant S as 새 Setup.exe (PinCapture.iss Code 영역)
    participant Q as 설치돼 있던 PinCapture.exe --quit
    participant A as 실행 중인 핀캡처
    participant N as 새 버전 핀캡처
    S->>S: PrepareToInstall → IsAppRunning<br/>OpenMutexW("PinCaptureRunning")
    alt 실행 중 아님
        S->>S: 바로 파일 설치로
    else 뮤텍스 접근 거부 (관리자 권한 인스턴스)
        S-->>S: 설치 중단, 트레이에서 직접 종료하라고 안내
    else 실행 중
        S->>Q: Exec, 끝날 때까지 대기
        Q->>A: QLocalSocket(SINGLETON_NAME) 로 "quit"
        A->>A: _on_singleton_msg → quit_app<br/>_save_geometry, hotkeys.stop, _release_singleton
        A->>A: _exit_now: 핀 창 닫기, QApplication.exit(0)
        Note over A: 프로세스 종료, OS 가 뮤텍스 해제
        loop 최대 10초, 100 ms 간격
            Q->>Q: OpenMutexW 로 종료 확인
        end
        Q-->>S: 종료 코드 0 (시간 초과 1, Setup 은 코드를 보지 않음)
        S->>S: 최대 5초 IsAppRunning 재확인
        opt 아직 실행 중
            S->>S: taskkill /F /IM PinCapture.exe, 최대 3초 확인
        end
    end
    S->>S: InstallDelete 로 _internal 비우기, Files 복사
    alt /SILENT 이고 실행 중이었음 (WasAppRunning)
        S->>N: PinCapture.exe --tray
    else 일반 설치
        S->>N: 마침 화면의 "핀캡처 실행" 체크 시 실행
    end
```

`--quit` 을 실행하는 것은 **설치돼 있던(이전 버전) EXE** 다. 그래서 `quit` 메시지와 뮤텍스 이름은 버전이 바뀌어도 유지해야 한다.

---

## 18. 프로세스 간 통신 (IPC)

채널:

| 채널 | 이름 | 범위 | 만드는 곳 | 쓰는 곳 |
|---|---|---|---|---|
| `QLocalServer` (Windows 명명 파이프) | `SINGLETON_NAME` = `pincapture-single-instance-<sha1(도메인\사용자\|홈 폴더) 앞 10자리>-<세션 ID>` (Windows 외: `pincapture-single-instance`) | 사용자·홈·로그온 세션별. `UserAccessOption` 으로 같은 사용자만 연결 | `main()` | 두 번째 실행(`main`, 연결 대기 300 ms), `_send_quit_to_running`(1초) |
| 이름 있는 뮤텍스 | `APP_MUTEX_NAME` = `PinCaptureRunning` | 세션 (접두어 없음 = `Local\`) | `main()` → `_APP_MUTEX`, 프로세스가 끝날 때까지 보유 | `PinCapture.iss` 의 `IsAppRunning`, `_send_quit_to_running` 의 종료 확인 |

`_singleton_name()` 은 홈 폴더도 해시에 넣는다 — 임시 홈을 쓰는 시험의 `--quit` 이 실제로 켜져 있는 핀캡처를 끄지 않게 하기 위함. Windows가 아니면 이름은 상수 `pincapture-single-instance`다. 시험의 별도 프로세스는 `tests/_isolation.py`의 `isolated_env`로 홈과 `save_dir`를 함께 격리한다. 사진 폴더는 Known Folder API라 `USERPROFILE`만으로는 바뀌지 않는다. `tests/conftest.py`는 세션이 끝날 때 클립보드를 비운 다음 `os._exit`로 Qt 정적 소멸자를 건너뛴다.

메시지 (`MainToolbar._on_singleton_msg`). 형식: ASCII 바이트 그대로, 줄바꿈·응답 없음. 받는 쪽은 `decode(errors="ignore").strip().lower()`.

| 보내는 쪽 | 바이트 | 받는 쪽 동작 |
|---|---|---|
| `main()` — 이미 실행 중일 때 일반 실행 (바로가기·시작 메뉴) | `show` | 소스 실행이고 `pincapture.py` 가 시작 때보다 0.5초 넘게 새로우면 `restart_app()` (개발용 자동 갱신), 아니면 `_bring_to_front()` |
| `main()` — 이미 실행 중일 때 `--tray` (자동 실행 중복) | `tray` | 아무것도 안 함 |
| `_send_quit_to_running()` — `--quit` (설치·제거 프로그램) | `quit` | `QTimer.singleShot(0, quit_app)` |
| 빈 연결, 그 밖의 값 | — | 무시 |

---

## 19. 환경 변수

| 변수 | 설정하는 곳 | 효과 |
|---|---|---|
| `PINCAP_NO_LOG` | `build.py`(아이콘 그리기, 연기 시험), `tests/` | `_setup_logging` 건너뜀 |
| `PINCAP_REEXEC` | `_handle_missing_deps` | 다른 Python 으로 재실행된 표시 (재실행 반복 방지). `restart_app` 이 지움 |
| `PINCAP_TEST_AUTOEXIT` | 수동 시험 | `_finish` 후 `SAVED:<경로>` 출력, 300 ms 뒤 종료 |
| `PINCAP_TEST_RESTART` | 수동 시험 | 시작 1.5초 뒤 `restart_app` |
| `PYINSTALLER_RESET_ENVIRONMENT` | `restart_app` (EXE) | 새 프로세스가 곧 정리될 부모의 PyInstaller 런타임을 물려받지 않게 |
| `QT_QPA_PLATFORM=offscreen` | `tests/`, `build.py` 연기 시험, `main`(Windows 외 `--selftest`) | 화면 없이 Qt 실행. 이때 트레이 없음(`_tray is None`), `force_foreground` 는 아무것도 안 함 |
| `PINCAPTURE_MATH_DIR` | 사용자가 직접 | 수식 ONNX·토크나이저를 추가로 찾을 폴더. 비어 있으면 설치 버튼이 푼 `~/.pincapture/models/formula` 와 `~/.pincapture/math` 를 쓴다 |

---

## 20. 깨뜨리면 안 되는 규칙

1. `APP_USER_MODEL_ID`(`"pincapture.app"`) = `PinCapture.iss` 의 `#define AppUserModelID`, `APP_MUTEX_NAME`(`"PinCaptureRunning"`) = `#define AppMutex`. 하나만 바꾸면 작업 표시줄 고정·실행 감지가 깨짐.
2. `PinCapture.iss` 의 `AppId` GUID 는 절대 바꾸지 않음 (바꾸면 업그레이드가 아니라 별개 프로그램으로 설치됨).
3. 다시 실행·바로가기 명령은 항상 `launch_argv()` / `app_dir()` 로. EXE 에는 실제 `__file__` 이 없다.
4. 종료는 항상 `quit_app()`/`restart_app()` → `_exit_now()` → `QApplication.exit(0)`. `QApplication.quit()` 를 쓰지 않음.
5. `SINGLETON_NAME` 은 `_singleton_name()` 으로만 (사용자·홈·세션별), 서버는 `UserAccessOption`. 메시지 `show`/`tray`/`quit` 와 뮤텍스는 설치돼 있던 이전 버전 EXE 와의 약속이므로 유지.
6. 뮤텍스 핸들 `_APP_MUTEX` 는 프로세스가 끝날 때까지 닫지 않음 (`--quit` 과 설치 프로그램이 이걸로 종료를 확인).
7. 다른 회사의 화면 캡처 방지(DXGI/WGC 로 돌아가기, 후킹 해제 등)를 우회하는 코드는 넣지 않음. 감지(`is_pure_black`, `screens_capture_blocked`)와 설명(`_capture_blocked`)만.
8. 모든 캡처 경로는 `_finish(...)` 를 **정확히 한 번** 부른다. 안 부르면 `_capturing` 이 `True` 로 남아 이후 캡처가 전부 무시되고 창이 숨은 채로 남는다. 예외가 나는 경우는 `_try_capture` 가 대신 풀어 주므로, 새 단계도 `_try_capture` 를 거쳐 부른다.
9. `RegionCaptureSession` 은 끝날 때까지 `MainToolbar._session` 이 참조를 쥔다 (안 그러면 가비지 수집).
10. `history` 와 `listw` 의 순서는 항상 일치 (12.6).
11. `HotkeyManager` 는 창 프로시저 안에서 시그널만 emit (큐 연결). 캡처나 위젯 작업을 직접 하지 않음. 등록과 해제는 메인 스레드에서만.
12. `set_window_taskbar_identity` 는 메인 창을 처음 `show()` 하기 전에.
13. `APP_VERSION = "X.Y.Z"` 줄 형식 유지 (큰따옴표, `=` 양쪽 공백 한 칸). `build.py` 와 CI 태그 검사가 정규식으로 읽는다.
14. 빌드는 PyInstaller **onedir** 유지 (onefile 은 시작 6~14초, onedir 약 3초). 안 쓰는 Qt 플러그인은 `PinCapture.spec` 의 `DROP` 에서 빼고 `build.py` 의 `MUST_HAVE`/`MUST_NOT` 가 검사 — 둘과 `THIRD_PARTY_NOTICES.txt` 를 함께 맞춘다.
15. 캡처나 단축키가 띄우는 창(정지 화면, 핀, 표시 도구, 안내)은 `show()` 뒤에 `_unblock_from_dialog()` 를 부른다. 안 부르면 설정 창이 열려 있을 때 입력을 받지 못하는 창이 화면을 덮는다.
16. `.iss` 와 `installer/docs/*.txt` 는 UTF-8 BOM + CRLF (Inno 는 BOM 이 있어야 한글을 읽음, `.gitattributes` 참고).
17. 새 외부 의존성은 `installer/docs/THIRD_PARTY_NOTICES.txt` 고지 + `installer/docs/licenses/` 라이선스 원문 추가.

---

## 21. "X 를 바꾸려면" 빠른 표

| 바꿀 것 | 고칠 곳 |
|---|---|
| **UI 문구** | 번역 테이블 없음 — `pincapture.py` 안의 리터럴. 위치: `_excepthook`, `_handle_missing_deps`, `SelectionOverlay.paintEvent`(안내 태그), `PinWindow`(툴팁·`contextMenuEvent`), `PreviewPane.paintEvent`, `create_shortcut`, `SettingsDialog`, `MainToolbar` 의 `_build_ui`·`_update_tooltips`·`_build_tray`·`closeEvent`·`_capture_blocked`·`_notify`·`_refresh_info`·`_copy_selected`·`_save_selected_as`. 말투는 모두 해요체이고 `tests/test_texts.py` 가 소스를 읽어 검사한다. 다른 시험도 일부 문구를 검사: `tests/test_history.py`(`"2개 선택"`, `"목록에서 제거 (2)"`, `"아직 캡처가 없어요"`), `tests/test_capture_blocked.py`(`"전자문서"`, `"닫"`, 버튼에 `"다시 시작"` 없음). 버튼·메뉴 이름을 바꾸면 `installer/docs/사용법.txt` 와 `docs/images/*.png`(13절 방법으로 다시 생성)도. 설치 프로그램 문구는 `installer/PinCapture.iss` 에 따로 |
| **새 캡처 모드** | ① `MainToolbar.capture` 에 분기·지연 (`_try_capture` 를 거쳐 부른다) ② `_run_<모드>()` 작성 — 차단 확인(`is_pure_black` + `screens_capture_blocked` → `_finish(None, None, …)` 후 `_capture_blocked()`), 끝에 `_finish` 정확히 한 번 ③ 버튼: `_build_ui` 에 `ToolButton` + `make_icon` 용 `_draw_<종류>` ④ `_update_tooltips` ⑤ 트레이: `_build_tray` ⑥ 단축키: `DEFAULTS["hotkeys"]` 키 + `HOTKEY_LABELS` (`HotkeyManager` 는 모드 문자열을 그대로 emit) ⑦ 명령줄: `main()` 의 `add_argument` 와 캡처 플래그 루프 ⑧ 시험 `tests/test_capture_blocked.py` 방식 ⑨ `사용법.txt` |
| **새 설정** | ① `DEFAULTS` 에 키 (기존 사용자는 `load_config` 병합으로 자동 기본값) ② `SettingsDialog.__init__` 에 위젯, `_accept` 에서 `cfg` 에 기록 ③ 쓰는 곳에서 `self.cfg["키"]` ④ 시험 픽스처가 끄거나 고정해야 하면 `tests/conftest.py` 의 `toolbar` 의 `cfg.update` ⑤ 2절 표, `사용법.txt` |
| **새 트레이 메뉴 항목** | `MainToolbar._build_tray` 에 `m.addAction(문구, 슬롯)`. 트레이가 없는 환경(`_tray is None`)에서도 같은 기능에 닿을 길이 필요하면 메인 창 버튼도 |
| **단축키 형식·파싱** | 설정 파일 형식은 `<ctrl>+<alt>+a` (0.10.4 까지 쓴 pynput 문법과 같음. 예전 설정 파일을 계속 읽어야 함). 읽기: `_read_hotkey` 와 그 위의 키 이름 표. 등록·건너뛰기: `HotkeyManager.restart`. 겹친 조합 가로채기: `_HotkeyFilter`. 입력 검사: `SettingsDialog._accept`. 안내 문구: `SettingsDialog.__init__` 의 placeholder·`tip`, 실패 이유는 `hotkey_failure_text`. 기본값: `DEFAULTS["hotkeys"]`. 표시: `hotkey_label`. 시험: `tests/test_hotkeys.py` |
| **앱 버전** | `APP_VERSION` 한 곳 + 파일 맨 위 주석 이력. 태그는 `vX.Y.Z` 가 `APP_VERSION` 과 같아야 CI 통과 |
| **색·스타일** | 색 상수(`ACCENT` 등)와 `_build_ui`·`ToolButton`·`_header_btn` 의 스타일시트. 미리보기 배경·오버레이 어둡기는 `PreviewPane.paintEvent`·`SelectionOverlay.paintEvent` 에 직접 |
| **앱 아이콘** | `make_app_icon`. 소스 실행은 `~/.pincapture/pincapture.ico` 를 한 번만 만들므로 바꾼 뒤 그 파일을 지워야 바로가기·작업 표시줄에 반영. EXE 아이콘은 다시 빌드 |
| **저장 파일 이름** | `MainToolbar._save_image` (일괄 저장·임시 파일 이름은 `_save_selected_as`, `_as_files`) |
| **보관함 개수** | 시작 시 불러오는 수: `_scan_existing_files` (60). 최대 보관: `_trim_history` (150). 썸네일 폭: `HistoryEntry.THUMB_W` |
| **캡처 차단 안내** | `MainToolbar._capture_blocked` (안내 창·트레이 알림). 판정 기준은 `is_mostly_black`, `screens_capture_blocked` (`is_pure_black` 은 완전 검정) |
| **새 명령줄 옵션** | `main()` 의 `argparse`. 다른 인스턴스에 전달해야 하면 새 메시지를 정해 `_on_singleton_msg` 에 처리 추가 (18절 표 갱신). 설치 프로그램이 쓰는 옵션이면 `PinCapture.iss` |
| **Qt 모듈·이미지 형식 추가** | `PinCapture.spec` 의 `DROP`, `build.py` 의 `MUST_HAVE`/`MUST_NOT`, `THIRD_PARTY_NOTICES.txt` (지금은 PNG·JPG·ICO 만, QtNetwork 는 로컬 소켓에만 사용) |

---

## 22. 알아 두면 좋은 동작

- 저장하지 않은 캡처(자동 저장을 끈 경우, 기본 설정의 핀 캡처, 저장에 실패한 것)는 원본 `QImage` 를 메모리에 계속 쥔다. 다른 곳에 없기 때문이다. 큰 모니터에서 그런 캡처를 많이 하면 최대 150장까지 메모리에 남는다 (4K 한 장이 33MB).
- JPG 로 저장하면 예전 캡처를 보관함에서 복사하거나 핀으로 띄울 때 파일의 화질 그대로다. 방금 찍은 것만 원본이다.
- 창 캡처의 폴백(`PrintWindow` 실패 시)은 화면에 보이는 대로 잘라낸다. 다른 창에 가려진 부분은 그 창이 찍히고, 모니터 밖으로 나간 부분은 없다.
- 창 캡처는 "활성 창" 기준. 핀캡처 버튼이나 트레이 메뉴로 찍으면 `_track_foreground` 가 기억한 직전 프로그램 창이 대상이다. 작업 표시줄, 바탕 화면, 시작 메뉴는 앞에 있어도 찍지 않는다 (필요하면 영역 캡처).
- `PinWindow` 의 "다른 이름으로 저장" 기본 폴더는 홈 (`save_dir` 아님).
- `_send_quit_to_running` 은 뮤텍스가 "안 열리면" 종료로 본다. 관리자 권한 인스턴스는 접근 거부라 잘못 "종료 확인"될 수 있지만, 설치 프로그램은 그 경우를 `IsAppRunning` 에서 먼저 걸러 `--quit` 을 부르지 않는다.
- 정부24 전자문서 뷰어(ezPDFReader 2.0G)와 함께 설치되는 Teruten WebCube 가 실행 중이면 모든 GDI 캡처가 검게 나오고, pytest 프로세스에 주입되면 `Windows fatal exception: access violation` 이 한 번 찍힐 수 있다 (시험은 통과, 무해).
