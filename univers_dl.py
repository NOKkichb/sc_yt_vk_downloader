import argparse
import ctypes
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tkinter as tk
from tkinter import filedialog, messagebox
import urllib.request
import winreg
import yt_dlp

GITHUB_UPDATE_URL = 'https://github' + '.com/NOKkichb/sc_yt_vk_downloader/releases/latest/download/dl.exe'

APP_NAME = 'MediaDownloader'
INSTALL_DIR = os.path.join(os.environ.get('LOCALAPPDATA', os.path.expanduser('~')), APP_NAME)
BIN_DIR = os.path.join(INSTALL_DIR, 'bin')
CONFIG_FILE = os.path.join(INSTALL_DIR, 'config.json')
DEFAULT_LINKS_FILE = os.path.join(INSTALL_DIR, 'links.txt')
PROXY_FILE = os.path.join(INSTALL_DIR, 'proxy.txt')
ARCHIVE_FILE = os.path.join(INSTALL_DIR, 'archive.txt')
ARCHIVE_MAP_FILE = os.path.join(INSTALL_DIR, 'archive_map.json')

AUDIO_FORMATS = ['mp3', 'wav', 'flac', 'm4a', 'opus']
VIDEO_FORMATS = ['mp4', 'mkv', 'webm']
ALL_FORMATS = AUDIO_FORMATS + VIDEO_FORMATS

LINKS_TEMPLATE = (
    '====================================================================\n'
    '  СПИСОК ССЫЛОК ДЛЯ МАССОВОГО СКАЧИВАНИЯ (sc_yt_vk_downloader)\n'
    '====================================================================\n'
    '  Как пользоваться:\n'
    '  1. Вставьте ссылки на треки, видео или плейлисты ниже (1 строка = 1 ссылка).\n'
    '  2. Сохраните файл (Ctrl + S).\n'
    '  3. Откройте консоль и введите команду: dl\n'
    '  * После успешной загрузки ссылки очистятся, а эта шапка останется.\n'
    '====================================================================\n\n'
)

PROXY_TEMPLATE = (
    '# ====================================================================\n'
    '#  СПИСОК ПРОКСИ ДЛЯ АВТОМАТИЧЕСКОЙ РОТАЦИИ (sc_yt_vk_downloader)\n'
    '# ====================================================================\n'
    '#  Впишите сюда один или несколько прокси (по одному на строку).\n'
    '#  Если прокси не отвечает или выдает ошибку 503, программа сама\n'
    '#  переключится на следующий из списка.\n'
    '#\n'
    '#  Примеры форматов (уберите символ # в начале строки для активации):\n'
    '#  socks5://127.0.0.1:10808\n'
    '#  http://127.0.0'
    '#  socks5://логин:пароль@ip_адрес:порт\n'
    '#  http://логин:пароль@ip_адрес:порт\n'
    '# ====================================================================\n\n'
)
def get_desktop_dir() -> str:
    buf = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(0, 0x0010, 0, 0, buf) == 0 and buf.value:
        return buf.value
    return os.path.join(os.path.expanduser('~'), 'Desktop')

def init_links_file(links_path: str):
    if not os.path.exists(links_path):
        try:
            with open(links_path, 'w', encoding='utf-8') as f:
                f.write(LINKS_TEMPLATE)
        except Exception as e:
            print(f'[Предупреждение] Не удалось создать {links_path}: {e}')

def init_proxy_file():
    if not os.path.exists(PROXY_FILE):
        try:
            with open(PROXY_FILE, 'w', encoding='utf-8') as f:
                f.write(PROXY_TEMPLATE)
        except Exception:
            pass

def update_user_path(remove: bool = False):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Environment', 0, winreg.KEY_READ | winreg.KEY_WRITE) as key:
            try:
                current_path, reg_type = winreg.QueryValueEx(key, 'Path')
            except FileNotFoundError:
                current_path, reg_type = '', winreg.REG_EXPAND_SZ

            paths = [p.strip() for p in current_path.split(';') if p.strip()]
            target_folders = {INSTALL_DIR.lower(), BIN_DIR.lower()}

            if remove:
                new_paths = [p for p in paths if p.lower() not in target_folders]
                changed = len(new_paths) != len(paths)
            else:
                new_paths = list(paths)
                changed = False
                for folder in (INSTALL_DIR, BIN_DIR):
                    if not any(p.lower() == folder.lower() for p in new_paths):
                        new_paths.append(folder)
                        changed = True

            if changed:
                winreg.SetValueEx(key, 'Path', 0, reg_type, ';'.join(new_paths))
                ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, 'Environment', 0x0002, 1000, None)
                if not remove:
                    print('[Установка] Команда dl добавлена в системный PATH.')
    except Exception as e:
        print(f'[Система] Не удалось обновить PATH: {e}')

def ensure_installed_and_in_path() -> bool:
    os.makedirs(INSTALL_DIR, exist_ok=True)
    os.makedirs(BIN_DIR, exist_ok=True)
    init_proxy_file()
    os.environ['PATH'] = f"{INSTALL_DIR};{BIN_DIR};{os.environ.get('PATH', '')}"

    is_first_install = False

    if getattr(sys, 'frozen', False):
        current_exe = os.path.abspath(sys.executable)
        target_exe = os.path.join(INSTALL_DIR, 'dl.exe')

        if current_exe.lower() != target_exe.lower():
            is_first_install = True
            try:
                shutil.copy2(current_exe, target_exe)
                print(f'[Установка] Программа установлена в: {target_exe}')
            except Exception as e:
                print(f'[Установка] Не удалось скопировать exe: {e}')

        update_user_path(remove=False)

    return is_first_install

def uninstall_app():
    print('\n=== УДАЛЕНИЕ ПРОГРАММЫ sc_yt_vk_downloader ===')
    print('Будут удалены: сама программа (dl.exe), временные файлы и запись в PATH.')
    print('Будут СОХРАНЕНЫ: база скачанных треков (archive.txt), proxy.txt и links.txt.')
    confirm = input('\nВы уверены, что хотите удалить программу? [y = да, n = отмена]: ').strip().lower()
    if confirm not in ('y', 'yes', 'д', 'да'):
        print('Удаление отменено.')
        return

    update_user_path(remove=True)

    for file_path in (CONFIG_FILE, os.path.join(INSTALL_DIR, 'dl.exe.old')):
        if os.path.exists(file_path):
            try:
                os.remove(file_path)
            except Exception:
                pass

    if os.path.exists(BIN_DIR):
        shutil.rmtree(BIN_DIR, ignore_errors=True)

    target_exe = os.path.join(INSTALL_DIR, 'dl.exe')
    print(f'\nПрограмма удалена. Ваша история загрузок и прокси остались в:\n  {INSTALL_DIR}')

    if getattr(sys, 'frozen', False) and os.path.exists(target_exe):
        subprocess.Popen(
            f'cmd /c ping 127.0.0.1 -n 3 > nul & del /f /q "{target_exe}"',
            shell=True,
            creationflags=0x08000000
        )

def select_output_folder_gui(initial_dir: str = None) -> str:
    root = tk.Tk()
    root.withdraw()
    root.attributes('-topmost', True)
    selected = filedialog.askdirectory(
        title='Выберите папку для сохранения скачанных треков и видео',
        initialdir=initial_dir or os.path.join(os.path.expanduser('~'), 'Downloads')
    )
    root.destroy()
    return os.path.normpath(selected) if selected else ''

def get_or_init_config(force_select_dir: bool = False) -> dict:
    config = {}
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                config = json.load(f)
        except Exception:
            config = {}

    changed = False

    if force_select_dir or not config.get('output_dir') or not os.path.exists(config['output_dir']):
        print('\nОткройте окно выбора папки в Проводнике...')
        chosen = select_output_folder_gui(config.get('output_dir'))
        if chosen:
            config['output_dir'] = chosen
        elif not config.get('output_dir'):
            fallback = os.path.join(os.path.expanduser('~'), 'Downloads', 'MediaDownloader')
            os.makedirs(fallback, exist_ok=True)
            config['output_dir'] = fallback
            print(f'Папка не выбрана, используется стандартная: {fallback}')
        changed = True
        print(f'Папка сохранения установлена: {config["output_dir"]}')

    if not config.get('links_file'):
        root = tk.Tk()
        root.withdraw()
        root.attributes('-topmost', True)
        put_on_desktop = messagebox.askyesno(
            'Настройка sc_yt_vk_downloader',
            'Создать красиво оформленный файл links.txt на Рабочем столе?\n\n'
            'В него можно вписывать сразу много ссылок столбиком и качать их одной командой dl.'
        )
        root.destroy()

        if put_on_desktop:
            config['links_file'] = os.path.join(get_desktop_dir(), 'links.txt')
        else:
            config['links_file'] = DEFAULT_LINKS_FILE
        changed = True

    init_links_file(config['links_file'])

    if changed:
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump(config, f, ensure_ascii=False, indent=2)

    return config

def ensure_dependencies():
    missing = []
    if not shutil.which('ffmpeg'):
        missing.append(('FFmpeg', 'Gyan.FFmpeg'))
    if not shutil.which('deno'):
        missing.append(('Deno', 'DenoLand.Deno'))

    if not missing:
        return

    print('\n[Проверка компонентов] Обнаружены недостающие модули для конвертации и YouTube:')
    for name, pkg_id in missing:
        print(f'  -> Устанавливаю {name} ({pkg_id})...')
        subprocess.run(
            ['winget', 'install', '--id', pkg_id, '-e', '--accept-source-agreements', '--accept-package-agreements'],
            check=False
        )

    winget_links = os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Microsoft', 'WinGet', 'Links')
    if os.path.exists(winget_links):
        os.environ['PATH'] = f"{winget_links};{os.environ.get('PATH', '')}"
JUNK_REGEXES = [
    re.compile(
        r'\s*[\(\[\{][^)\]\}]*(?:official|music\s*video|lyric|lyrics|audio|visualizer|hd|4k|8k|hq|'
        r'remaster(?:ed)?|explicit|clean|version|ver\.?|mv|pv|live|full|sub|rus|eng)[^)\]\}]*[\)\]\}]',
        re.IGNORECASE
    ),
    re.compile(
        r'\s*[-–—|]\s*(?:official\s*(?:music\s*)?video|official\s*audio|lyric\s*video|lyrics|visualizer|full\s*album|hq|hd|4k).*$',
        re.IGNORECASE
    ),
    re.compile(r'\s+(?:feat\.?|ft\.?)\s+.*$', re.IGNORECASE),
    re.compile(r'\s*-\s*Topic$', re.IGNORECASE),
]
TIME_RE = re.compile(r'(?:^|\s)(\d{1,2}:)?(\d{1,2}):(\d{2})(?:\s|$)')
ARTIST_SPLIT_RE = re.compile(r'^([^-–—]{2,45}?)\s+[-–—]\s+(.+)$')

def get_clipboard_urls() -> list[str]:
    try:
        res = subprocess.run(
            ['powershell', '-NoProfile', '-Command', 'Get-Clipboard'],
            capture_output=True, text=True, encoding='utf-8', errors='ignore'
        )
        return [
            line.strip() for line in res.stdout.strip().splitlines()
            if line.strip().startswith(('http://', 'https://')) and ' ' not in line.strip()
        ]
    except Exception:
        return []

def load_archive_map() -> dict:
    if os.path.exists(ARCHIVE_MAP_FILE):
        try:
            with open(ARCHIVE_MAP_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            return {}
    return {}

def save_archive_map(data: dict):
    tmp_file = ARCHIVE_MAP_FILE + '.tmp'
    with open(tmp_file, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp_file, ARCHIVE_MAP_FILE)

def sync_archive_with_disk():
    archive_map = load_archive_map()
    if not archive_map:
        return

    removed_ids = set()
    updated_map = {}

    for entry_id, paths in archive_map.items():
        existing_paths = [p for p in paths if os.path.exists(p)]
        if existing_paths:
            updated_map[entry_id] = existing_paths
        else:
            removed_ids.add(entry_id)

    if removed_ids:
        save_archive_map(updated_map)
        if os.path.exists(ARCHIVE_FILE):
            with open(ARCHIVE_FILE, 'r', encoding='utf-8') as f:
                lines = f.readlines()
            with open(ARCHIVE_FILE, 'w', encoding='utf-8') as f:
                for line in lines:
                    if line.strip() not in removed_ids:
                        f.write(line)
        print(f'Синхронизация архива: удалено записей для стертых файлов — {len(removed_ids)}')

def clean_title_text(text: str) -> str:
    if not text:
        return ''
    cleaned = text
    for regex in JUNK_REGEXES:
        cleaned = regex.sub('', cleaned)
    cleaned = re.sub(r'\s{2,}', ' ', cleaned).strip(' -–—_')
    return cleaned if cleaned else text

def smart_split_artist_title(uploader: str, title: str) -> tuple[str, str]:
    clean_up = clean_title_text(uploader)
    clean_ti = clean_title_text(title)

    sep_match = ARTIST_SPLIT_RE.match(clean_ti)
    if sep_match:
        return sep_match.group(1).strip(), sep_match.group(2).strip()

    if clean_up and clean_ti.lower().startswith(clean_up.lower() + ' '):
        trimmed_track = clean_ti[len(clean_up):].strip(' -–—_')
        if trimmed_track:
            return clean_up, trimmed_track

    return clean_up, clean_ti

def parse_chapters_from_description(description: str, total_duration: float | None) -> list[dict]:
    if not description:
        return []

    raw_entries = []
    for line in description.splitlines():
        line = line.strip()
        if not line:
            continue
        match = TIME_RE.search(line)
        if match:
            hours = int(match.group(1)[:-1]) if match.group(1) else 0
            minutes = int(match.group(2))
            seconds = int(match.group(3))
            start_sec = hours * 3600 + minutes * 60 + seconds

            title = (line[:match.start()] + ' ' + line[match.end():]).strip(' -–—|:•*[]()')
            title = clean_title_text(title) or f'Track_{len(raw_entries) + 1:02d}'
            raw_entries.append((start_sec, title))

    if len(raw_entries) < 2:
        return []

    raw_entries.sort(key=lambda x: x[0])
    chapters = []
    for i, (start_time, title) in enumerate(raw_entries):
        if i + 1 < len(raw_entries):
            end_time = raw_entries[i + 1][0]
        else:
            end_time = total_duration if total_duration and total_duration > start_time else start_time + 300
        if end_time > start_time:
            chapters.append({
                'start_time': float(start_time),
                'end_time': float(end_time),
                'title': title,
            })
    return chapters

class SmartCleanerAndSplitterPP(yt_dlp.postprocessor.PostProcessor):
    def __init__(self, ydl=None, enable_split: bool = False):
        super().__init__(ydl)
        self.enable_split = enable_split

    def run(self, info):
        raw_uploader = info.get('artist') or info.get('uploader') or ''
        raw_title = info.get('track') or info.get('title') or ''
        smart_artist, smart_track = smart_split_artist_title(raw_uploader, raw_title)

        if smart_artist:
            info['uploader'] = smart_artist
            info['artist'] = smart_artist
        if smart_track:
            info['title'] = smart_track
            info['track'] = smart_track

        if self.enable_split and not info.get('chapters'):
            parsed = parse_chapters_from_description(info.get('description', ''), info.get('duration'))
            if parsed:
                self.to_screen(f'Найдено таймкодов в описании: {len(parsed)}. Запускаю умную нарезку...')
                info['chapters'] = parsed
            else:
                self.to_screen('Таймкоды не найдены. Сохраняю целым файлом.')
                filepath = info.get('filepath') or info.get('_filename')
                if filepath:
                    new_path = os.path.join(os.path.dirname(os.path.dirname(filepath)), os.path.basename(filepath))
                    info['filepath'] = new_path
                    info['_filename'] = new_path

        return [], info

class ArchiveTrackerPP(yt_dlp.postprocessor.PostProcessor):
    def run(self, info):
        extractor = info.get('extractor_key', '').lower()
        video_id = info.get('id')
        filepath = info.get('filepath') or info.get('_filename')

        if extractor and video_id and filepath:
            entry_id = f'{extractor} {video_id}'
            archive_map = load_archive_map()
            paths = archive_map.get(entry_id, [])
            abs_path = os.path.abspath(filepath)
            if abs_path not in paths:
                paths.append(abs_path)
            archive_map[entry_id] = paths
            save_archive_map(archive_map)

        return [], info
def get_proxy_list() -> list[str]:
    """Читает все активные прокси из proxy.txt (игнорируя комментарии # и пустые строки)."""
    if os.path.exists(PROXY_FILE):
        with open(PROXY_FILE, 'r', encoding='utf-8') as f:
            proxies = [
                line.strip() for line in f
                if line.strip() and not line.strip().startswith('#')
            ]
            random.shuffle(proxies)
            return proxies
    return []

def get_default_cookies() -> str | None:
    cookie_file = os.path.join(INSTALL_DIR, 'cookies.txt')
    return cookie_file if os.path.exists(cookie_file) else None

def get_links_from_file(links_path: str) -> list[str]:
    if os.path.exists(links_path):
        with open(links_path, 'r', encoding='utf-8') as f:
            return [
                line.strip() for line in f
                if line.strip().startswith(('http://', 'https://'))
            ]
    return []

def clear_links_file(links_path: str):
    if os.path.exists(links_path):
        with open(links_path, 'w', encoding='utf-8') as f:
            f.write(LINKS_TEMPLATE)
        print('Ссылки из links.txt очищены (шапка-инструкция сохранена).')

def self_update():
    if not getattr(sys, 'frozen', False):
        print('Обновляю библиотеку yt-dlp...')
        subprocess.run([sys.executable, '-m', 'pip', 'install', '-U', 'yt-dlp'], check=False)
        return

    if not GITHUB_UPDATE_URL:
        print('Ссылка для автообновления (GITHUB_UPDATE_URL) не задана в коде.')
        return

    print('Скачиваю обновление dl.exe с GitHub...')
    current_exe = os.path.abspath(sys.executable)
    new_exe = current_exe + '.new'
    old_exe = current_exe + '.old'

    try:
        urllib.request.urlretrieve(GITHUB_UPDATE_URL, new_exe)
        if os.path.exists(old_exe):
            os.remove(old_exe)
        os.rename(current_exe, old_exe)
        os.rename(new_exe, current_exe)
        print('Обновление успешно установлено! Перезапустите dl.')
    except Exception as e:
        print(f'Ошибка при обновлении: {e}')

def search_youtube_interactive(query: str, proxy: str = None) -> str | None:
    print(f'\nИщу на YouTube: «{query}»...')
    search_opts = {'quiet': True, 'no_warnings': True, 'extract_flat': True}
    if proxy:
        search_opts['proxy'] = proxy

    try:
        with yt_dlp.YoutubeDL(search_opts) as ydl:
            result = ydl.extract_info(f'ytsearch5:{query}', download=False)
            entries = result.get('entries', []) if result else []
    except Exception as e:
        print(f'Ошибка поиска: {e}')
        return None

    if not entries:
        print('По этому запросу ничего не найдено.')
        return None

    print('\nНайденные варианты:')
    for idx, entry in enumerate(entries, start=1):
        title = entry.get('title', 'Без названия')
        uploader = entry.get('uploader') or entry.get('channel') or 'Неизвестный автор'
        dur = entry.get('duration')
        dur_str = f'{int(dur // 60)}:{int(dur % 60):02d}' if dur else '?:??'
        print(f'  {idx}. {title} [{dur_str}] — {uploader}')

    while True:
        choice = input('\nВыберите номер трека (1-5) [Enter = 1, 0 = отмена]: ').strip()
        if choice == '0':
            return None
        if choice == '':
            selected = entries[0]
            break
        if choice.isdigit() and 1 <= int(choice) <= len(entries):
            selected = entries[int(choice) - 1]
            break
        print(f'Введите цифру от 1 до {len(entries)} или 0 для отмены.')

    video_id = selected.get('id')
    url = selected.get('url') or (('https://www.youtube' + '.com/watch?v=' + video_id) if video_id else None)
    print(f'Выбрано: {selected.get("title")}')
    return url

def build_parser(default_dir: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description='Автономный загрузчик с SoundCloud, YouTube и ВК.')
    parser.add_argument('query', nargs='*', help='Ссылка или название трека для поиска')
    parser.add_argument('-o', '--output', default=default_dir, help='Папка для сохранения')
    parser.add_argument('--set-dir', action='store_true', help='Выбрать новую папку сохранения через Проводник')
    parser.add_argument('--uninstall', action='store_true', help='Удалить программу (сохранив базу треков и прокси)')
    parser.add_argument('-f', '--format', default=None, choices=ALL_FORMATS, help='Формат выходного файла')
    parser.add_argument('-s', '--split', action='store_true', help='Умная нарезка по главам или таймкодам')
    parser.add_argument('-t', '--text', action='store_true', help='Скачать и вшить субтитры/текст песни')
    parser.add_argument('-n', '--normalize', action='store_true', help='Выровнять громкость треков (loudnorm)')
    parser.add_argument('-k', '--trim', action='store_true', help='Обрезать тишину в начале и конце трека')
    parser.add_argument('-a', '--playlist', action='store_true', help='Принудительно скачать весь плейлист/джем')
    parser.add_argument('-l', '--limit', type=int, default=50, help='Лимит треков для плейлиста/джема')
    parser.add_argument('-r', '--force', action='store_true', help='Игнорировать archive.txt и скачать повторно')
    parser.add_argument('-q', '--quick', action='store_true', help='Быстрый конвейерный режим')
    parser.add_argument('-u', '--update', action='store_true', help='Обновить программу')
    parser.add_argument('-c', '--cookies', default=get_default_cookies(), help='Путь к файлу cookies.txt')
    parser.add_argument('-p', '--proxy', default=None, help='Указать разовый адрес прокси')
    parser.add_argument('-d', '--no-proxy', action='store_true', help='Отключить прокси (качать напрямую)')
    return parser

def select_options_interactively(parser: argparse.ArgumentParser, args: argparse.Namespace) -> argparse.Namespace:
    print(f'\nПапка сохранения: {args.output}')
    print('Выберите формат и при необходимости добавьте флаги через пробел:')
    print('  Аудио: 1. mp3 (по умолчанию) | 2. m4a | 3. flac | 4. wav | 5. opus')
    print('  Видео: 6. mp4 | 7. mkv | 8. webm')
    print('  -----------------------------------------------------------------------')
    print('  Флаги: -s (нарезка по таймкодам) | -t (вшить текст)   | -n (громкость)')
    print('         -k (обрезать тишину)     | -r (скачать заново)| -a (весь плейлист)')
    print('         -l 20 (лимит треков)     | -d (без прокси)    | -q (быстрый режим)')
    print('         --set-dir (сменить папку)')
    print('  Пример: 1 -n -q   или просто Enter (для обычного mp3)\n')

    num_map = {'': 'mp3', '1': 'mp3', '2': 'm4a', '3': 'flac', '4': 'wav', '5': 'opus', '6': 'mp4', '7': 'mkv', '8': 'webm'}

    while True:
        tokens = input('Формат и флаги [Enter = mp3]: ').strip().split()
        try:
            interactive_args, leftover = parser.parse_known_args(tokens)
            fmt_token = leftover[0].lower() if len(leftover) == 1 else ('' if not leftover else '__invalid__')

            if fmt_token in num_map:
                args.format = num_map[fmt_token]
            elif fmt_token in ALL_FORMATS:
                args.format = fmt_token
            else:
                print('Неверный ввод. Укажите цифру (1-8) или формат, а флаги через пробел.')
                continue

            if interactive_args.set_dir:
                cfg = get_or_init_config(force_select_dir=True)
                args.output = cfg['output_dir']

            args.split = args.split or interactive_args.split
            args.text = args.text or interactive_args.text
            args.normalize = args.normalize or interactive_args.normalize
            args.trim = args.trim or interactive_args.trim
            args.force = args.force or interactive_args.force
            args.playlist = args.playlist or interactive_args.playlist
            args.no_proxy = args.no_proxy or interactive_args.no_proxy
            args.quick = args.quick or interactive_args.quick
            if interactive_args.limit != 50:
                args.limit = interactive_args.limit
            return args
        except SystemExit:
            print('Ошибка в параметрах флагов. Попробуйте снова.')
def download_media(urls: list[str], args: argparse.Namespace, from_batch_file: bool, links_path: str = DEFAULT_LINKS_FILE):
    os.makedirs(args.output, exist_ok=True)
    sync_archive_with_disk()

    fixed_urls = []
    for u in urls:
        m = re.search(r'youtube\.com/playlist\?list=(RD([a-zA-Z0-9_-]{11}))', u)
        if m:
            fixed_urls.append('https://www.youtube' + f'.com/watch?v={m.group(2)}&list={m.group(1)}')
        else:
            fixed_urls.append(u)
    urls = fixed_urls

    is_video = args.format in VIDEO_FORMATS
    has_playlist = args.playlist or any(
        any(k in u.lower() for k in ['list=', '/playlist', '/sets/', '/album/']) for u in urls
    )

    if args.split:
        outtmpl = {
            'default': os.path.join(args.output, '%(title)s', '%(title)s.%(ext)s'),
            'chapter': os.path.join(args.output, '%(title)s', '%(section_number)02d - %(section_title)s.%(ext)s'),
        }
    elif has_playlist:
        outtmpl = os.path.join(args.output, '%(playlist_title,title)s', '%(playlist_index)02d - %(uploader)s - %(title)s.%(ext)s')
    else:
        outtmpl = os.path.join(args.output, '%(uploader)s - %(title)s.%(ext)s')

    # Формируем очередь прокси для ротации
    if args.no_proxy:
        proxy_candidates = [None]
    elif args.proxy:
        proxy_candidates = [args.proxy]
    else:
        file_proxies = get_proxy_list()
        proxy_candidates = file_proxies if file_proxies else [None]

    last_error = None

    for idx, active_proxy in enumerate(proxy_candidates, start=1):
        ydl_opts = {
            'outtmpl': outtmpl,
            'restrictfilenames': True,
            'keepvideo': False,
            'quiet': False,
            'no_warnings': True,
            'ignoreerrors': has_playlist,
            'noplaylist': not has_playlist,
            'retries': 5 if len(proxy_candidates) > 1 else 20,
            'fragment_retries': 5 if len(proxy_candidates) > 1 else 20,
            'retry_sleep_functions': {'http': lambda n: 2},
            'http_chunk_size': 2097152,
            'postprocessors': [],
        }

        audio_filters = []
        if args.trim and not is_video:
            audio_filters.append('silenceremove=start_periods=1:start_duration=0.5:start_threshold=-50dB:stop_periods=-1:stop_duration=0.5:stop_threshold=-50dB')
        if args.normalize and not is_video:
            audio_filters.append('loudnorm=I=-14:TP=-1.5:LRA=11')

        extract_args = []
        if audio_filters:
            extract_args.extend(['-af', ','.join(audio_filters)])
        if args.format == 'mp3':
            extract_args.extend(['-id3v2_version', '3'])

        if extract_args or not is_video:
            pp_args = {}
            if extract_args:
                pp_args['ExtractAudio'] = extract_args
            if not is_video:
                pp_args['ThumbnailsConvertor'] = ['-pix_fmt', 'yuvj420p']
                if args.format == 'mp3':
                    pp_args['EmbedThumbnail'] = ['-id3v2_version', '3']
            ydl_opts['postprocessor_args'] = pp_args

        if has_playlist:
            ydl_opts['yes_playlist'] = True
            ydl_opts['playlistend'] = args.limit

        if not args.force:
            ydl_opts['download_archive'] = ARCHIVE_FILE

        if is_video:
            ydl_opts['format'] = 'bestvideo+bestaudio/best'
            ydl_opts['merge_output_format'] = args.format
        else:
            ydl_opts['format'] = 'bestaudio/best/bestvideo*+bestaudio'
            ydl_opts['writethumbnail'] = True
            ydl_opts['postprocessors'].extend([
                {'key': 'FFmpegExtractAudio', 'preferredcodec': args.format, 'preferredquality': '320'},
                {'key': 'FFmpegThumbnailsConvertor', 'format': 'jpg'},
            ])

        if args.split:
            ydl_opts['postprocessors'].append({'key': 'FFmpegSplitChapters', 'force_keyframes': False})

        if args.text:
            ydl_opts['writesubtitles'] = True
            ydl_opts['writeautomaticsub'] = True
            ydl_opts['subtitleslangs'] = ['ru', 'en']
            ydl_opts['postprocessors'].append({'key': 'FFmpegEmbedSubtitle', 'already_have_subtitle': False})

        if not is_video:
            ydl_opts['postprocessors'].append({'key': 'EmbedThumbnail'})
        ydl_opts['postprocessors'].append({'key': 'FFmpegMetadata'})

        if args.cookies and os.path.exists(args.cookies):
            ydl_opts['cookiefile'] = args.cookies
        if active_proxy:
            ydl_opts['proxy'] = active_proxy

        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                ydl.add_post_processor(SmartCleanerAndSplitterPP(ydl, enable_split=args.split), when='pre_process')
                ydl.add_post_processor(ArchiveTrackerPP(ydl), when='after_move')

                print(f'\nЗагружаем ссылок: {len(urls)} | Формат: [{args.format.upper()}]')
                if has_playlist:
                    print(f'Режим плейлиста/джема: включен (лимит: {args.limit} треков)')
                if args.split:
                    print('Умная нарезка: включена')
                if args.trim and not is_video:
                    print('Обрезка тишины: включена')
                if args.normalize and not is_video:
                    print('Нормализация громкости: включена (-14 LUFS)')
                if args.text:
                    print('Субтитры/текст: включено встраивание (ru/en)')
                if active_proxy:
                    print(f'Используется прокси [{idx}/{len(proxy_candidates)}]: {active_proxy}')
                print('Ожидайте надписи «Готово!»...')

                ydl.download(urls)
                abs_output_dir = os.path.abspath(args.output)
                print(f'\nГотово! Файлы сохранены в папку: {abs_output_dir}')

                if from_batch_file:
                    clear_links_file(links_path)

                if not args.quick:
                    open_choice = input('Открыть папку в Проводнике? [y / Enter = да, n = нет]: ').strip().lower()
                    if open_choice in ('', 'y', 'yes', 'д', 'да', '1'):
                        os.startfile(abs_output_dir)
                return
        except Exception as e:
            last_error = e
            if idx < len(proxy_candidates):
                print(f'\n[Ротация прокси] Прокси {active_proxy} не справился ({e}). Пробую следующий ({idx + 1}/{len(proxy_candidates)})...')
            else:
                print(f'\nОшибка при скачивании: {last_error}', file=sys.stderr)
                if not args.quick:
                    input('Нажмите Enter для выхода...')
                sys.exit(1)
def main():
    if '--uninstall' in sys.argv:
        uninstall_app()
        return

    first_install = ensure_installed_and_in_path()
    ensure_dependencies()

    force_dir = '--set-dir' in sys.argv
    config = get_or_init_config(force_select_dir=force_dir)
    links_path = config['links_file']

    if first_install:
        print('\n====================================================================')
        print('  УСТАНОВКА УСПЕШНО ЗАВЕРШЕНА!')
        print('====================================================================')
        print(f'  Папка сохранения : {config["output_dir"]}')
        print(f'  Файл для списков : {links_path}')
        print(f'  Файл для прокси  : {PROXY_FILE}')
        print(f'  Папка программы  : {INSTALL_DIR}')
        print('\n  Краткий гайд по использованию (откройте командную строку / cmd):')
        print('    dl                     — скачать по ссылке из буфера обмена (или links.txt)')
        print('    dl "ссылка"            — скачать конкретный трек, видео или плейлист')
        print('    dl название трека      — найти топ-5 треков на YouTube и выбрать цифрой')
        print('    dl -u                  — проверить и установить обновления программы')
        print('    dl --set-dir           — сменить папку для сохранения треков')
        print('    dl --uninstall         — удалить программу (база треков и прокси останутся)')
        print('\n  Полезные флаги (можно вводить при выборе формата, например: 1 -n -q):')
        print('    -q   быстрый конвейерный режим (вставка ссылок подряд без перезапуска)')
        print('    -s   умная нарезка длинного микса на треки по таймкодам из описания')
        print('    -n   выравнивание громкости всех треков под единый стандарт (-14 LUFS)')
        print('    -k   автоматическая обрезка тишины в начале и конце трека')
        print('    -t   скачать и вшить субтитры / текст песни внутрь файла')
        print('    -a   принудительно скачать весь плейлист, альбом или джем целиком')
        print('    -d   отключить прокси и качать напрямую')
        print('    -r   скачать трек заново, игнорируя базу скачанных (archive.txt)')
        print('====================================================================')
        input('\nНажмите Enter, чтобы закрыть установщик...')
        return

    parser = build_parser(config['output_dir'])
    args = parser.parse_args()
    raw_query = ' '.join(args.query).strip()

    if args.update:
        self_update()
        if not raw_query:
            return

    from_batch = False
    active_proxies = [] if args.no_proxy else ([args.proxy] if args.proxy else get_proxy_list())
    search_proxy = active_proxies[0] if active_proxies else None

    if raw_query:
        if raw_query.startswith(('http://', 'https://')):
            target_urls = [raw_query]
        else:
            found_url = search_youtube_interactive(raw_query, proxy=search_proxy)
            if not found_url:
                sys.exit(0)
            target_urls = [found_url]
    else:
        target_urls = get_links_from_file(links_path)
        if target_urls:
            from_batch = True
            print(f'Найдено ссылок в links.txt: {len(target_urls)}')
        else:
            clip_urls = get_clipboard_urls()
            if clip_urls:
                print(f'Подхвачено ссылок из буфера обмена: {len(clip_urls)}')
                target_urls = clip_urls
            else:
                manual = input('\nВставьте ссылку (Ctrl+V -> Enter) или название трека для поиска: ').strip()
                if not manual:
                    sys.exit(0)
                if manual.startswith(('http://', 'https://')):
                    target_urls = [manual]
                else:
                    found_url = search_youtube_interactive(manual, proxy=search_proxy)
                    if not found_url:
                        sys.exit(0)
                    target_urls = [found_url]

    if not args.format:
        args = select_options_interactively(parser, args)

    download_media(target_urls, args, from_batch, links_path=links_path)

    if args.quick:
        print(f'\n--- Быстрый режим активен [{args.format.upper()}] ---')
        while True:
            try:
                next_input = input('\nВставьте ссылку (Ctrl+V -> Enter), запрос или Enter для буфера [0 = выход]: ').strip()
            except (KeyboardInterrupt, EOFError):
                break

            if next_input == '0':
                print('Выход из быстрого режима.')
                break

            if not next_input:
                next_urls = get_clipboard_urls()
                if not next_urls:
                    print('В буфере обмена нет ссылки. Скопируйте ссылку и нажмите Enter.')
                    continue
                print(f'Подхвачено из буфера: {len(next_urls)}')
            elif next_input.startswith(('http://', 'https://')):
                next_urls = [next_input]
            else:
                found_url = search_youtube_interactive(next_input, proxy=search_proxy)
                if not found_url:
                    continue
                next_urls = [found_url]

            download_media(next_urls, args, from_batch_file=False, links_path=links_path)

if __name__ == '__main__':
    main()
