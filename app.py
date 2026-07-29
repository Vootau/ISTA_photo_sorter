import os
import csv
import json
import shutil
import threading
import uuid
import re
import time
from datetime import datetime
from pathlib import Path

from flask import Flask, render_template, request, jsonify, Response, stream_with_context
from PIL import Image
from PIL.ExifTags import TAGS

app = Flask(__name__)

PROJECTS_FILE = Path.home() / '.photo_sorter_projects.json'

jobs = {}

SUPPORTED_EXTENSIONS = {'.jpg', '.jpeg', '.tiff', '.tif', '.png', '.webp', '.bmp', '.dng', '.cr2', '.nef', '.arw'}


def load_projects():
    if PROJECTS_FILE.exists():
        with open(PROJECTS_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    return []


def save_projects(projects):
    with open(PROJECTS_FILE, 'w', encoding='utf-8') as f:
        json.dump(projects, f, ensure_ascii=False, indent=2)


def get_exif_datetime(filepath):
    try:
        img = Image.open(filepath)
        exif_data = img._getexif()
        if exif_data:
            for tag_id, value in exif_data.items():
                tag_name = TAGS.get(tag_id, tag_id)
                if tag_name == 'DateTimeOriginal':
                    return datetime.strptime(value, '%Y:%m:%d %H:%M:%S')
        for tag_id, value in exif_data.items():
            tag_name = TAGS.get(tag_id, tag_id)
            if tag_name == 'DateTime':
                return datetime.strptime(value, '%Y:%m:%d %H:%M:%S')
    except Exception:
        return None
    return None


def get_file_datetime(filepath):
    ts = os.path.getmtime(filepath)
    return datetime.fromtimestamp(ts)


def has_header_keywords(row):
    keywords = ['название', 'name', 'объект', 'object', 'obj',
                'время', 'time', 'дата', 'date', 'datetime', 'timestamp',
                'конец', 'end', 'начало', 'start']
    combined = ' '.join(h.strip().lower() for h in row)
    for kw in keywords:
        if kw in combined:
            return True
    return False


def parse_survey_file(filepath):
    objects = []
    with open(filepath, 'r', encoding='utf-8-sig') as f:
        sample = f.read(4096)
        f.seek(0)
        try:
            dialect = csv.Sniffer().sniff(sample)
        except csv.Error:
            dialect = csv.excel
    with open(filepath, 'r', encoding='utf-8-sig') as f:
        reader = csv.reader(f, dialect)
        rows = list(reader)
    if not rows:
        return objects

    header = rows[0]
    header_lower = [h.strip().lower() for h in header]
    has_header = has_header_keywords(header)
    data_rows = rows[1:] if has_header and len(rows) > 1 else rows

    name_idx = None
    start_idx = None
    end_idx = None
    time_keywords = ['время', 'time', 'дата', 'date', 'datetime', 'timestamp']
    name_keywords = ['название', 'name', 'объект', 'object', 'obj', 'элемент', 'item']
    end_keywords = ['конец', 'end', 'окончание', 'finish', 'stop', 'до']

    for i, h in enumerate(header_lower):
        if any(k in h for k in name_keywords):
            name_idx = i
            break
    for i, h in enumerate(header_lower):
        if any(k in h for k in time_keywords):
            if start_idx is None:
                start_idx = i
            else:
                end_idx = i
                break
    for i, h in enumerate(header_lower):
        if any(k in h for k in end_keywords):
            end_idx = i
            break

    if name_idx is None:
        name_idx = 0
    if start_idx is None:
        start_idx = 1 if len(header) > 1 else 0

    for row in data_rows:
        if len(row) <= max(name_idx, start_idx, end_idx or 0):
            continue
        name = row[name_idx].strip()
        if not name:
            continue
        try:
            dt_start = parse_datetime(row[start_idx].strip())
        except Exception:
            continue
        dt_end = None
        if end_idx is not None and end_idx < len(row):
            try:
                dt_end = parse_datetime(row[end_idx].strip())
            except Exception:
                dt_end = dt_start
        if dt_end is None:
            dt_end = dt_start
        objects.append({'name': name, 'time_start': dt_start, 'time_end': dt_end})
    return objects


def parse_datetime(s):
    fmts = [
        '%Y-%m-%d %H:%M:%S',
        '%Y-%m-%d %H:%M',
        '%Y-%m-%dT%H:%M:%S',
        '%Y/%m/%d %H:%M:%S',
        '%Y/%m/%d %H:%M',
        '%d.%m.%Y %H:%M:%S',
        '%d.%m.%Y %H:%M',
        '%Y:%m:%d %H:%M:%S',
        '%Y%m%d_%H%M%S',
        '%Y-%m-%d',
        '%d.%m.%Y',
    ]
    for fmt in fmts:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    raise ValueError(f'Cannot parse datetime: {s}')


def sanitize_filename(name):
    return re.sub(r'[\\/*?:"<>|]', '_', name).strip()


def sorting_worker(job_id, photo_folder, save_path, survey_path):
    job = jobs[job_id]
    job['status'] = 'scanning'
    photo_folder = os.path.abspath(photo_folder)
    save_path = os.path.abspath(save_path)

    try:
        survey_objects = parse_survey_file(survey_path)
    except Exception as e:
        job['status'] = 'error'
        job['error'] = f'Ошибка парсинга файла обследования: {e}'
        return

    if not survey_objects:
        job['status'] = 'error'
        job['error'] = 'Файл обследования не содержит данных'
        return

    image_files = []
    for root, dirs, files in os.walk(photo_folder):
        for f in files:
            ext = os.path.splitext(f)[1].lower()
            if ext in SUPPORTED_EXTENSIONS:
                image_files.append(os.path.join(root, f))

    if not image_files:
        job['status'] = 'error'
        job['error'] = 'В указанной папке не найдено изображений'
        return

    total = len(image_files)
    job['total'] = total
    job['processed'] = 0
    job['status'] = 'processing'

    photo_data = []
    for idx, filepath in enumerate(image_files):
        dt = get_exif_datetime(filepath)
        if dt is None:
            dt = get_file_datetime(filepath)
        photo_data.append({'path': filepath, 'dt': dt, 'filename': os.path.basename(filepath)})

    obj_name = sanitize_filename(survey_objects[0]['name']) if len(survey_objects) == 1 else 'объект'
    try:
        os.makedirs(save_path, exist_ok=True)
    except Exception as e:
        job['status'] = 'error'
        job['error'] = f'Ошибка создания папки сохранения: {e}'
        return

    copied_count = 0
    for photo in photo_data:
        photo_dt = photo['dt']
        matched_obj = None
        for obj in survey_objects:
            if obj['time_start'] <= photo_dt <= obj['time_end']:
                matched_obj = obj
                break

        if matched_obj is None:
            job['processed'] += 1
            continue

        obj_name = sanitize_filename(matched_obj['name'])
        obj_folder = os.path.join(save_path, obj_name)
        try:
            os.makedirs(obj_folder, exist_ok=True)
        except Exception as e:
            job['status'] = 'error'
            job['error'] = f'Ошибка создания папки {obj_name}: {e}'
            return

        dt_str = photo_dt.strftime('%Y-%m-%d_%H-%M-%S')
        base_name = f'{obj_name}_{dt_str}'
        ext = os.path.splitext(photo['path'])[1].lower()
        dest_path = os.path.join(obj_folder, f'{base_name}{ext}')
        counter = 1
        while os.path.exists(dest_path):
            dest_path = os.path.join(obj_folder, f'{base_name}_{counter}{ext}')
            counter += 1

        try:
            shutil.copy2(photo['path'], dest_path)
            copied_count += 1
        except Exception as e:
            job['error'] = f'Ошибка копирования {photo["filename"]}: {e}'

        job['processed'] += 1

    job['status'] = 'completed'
    job['copied'] = copied_count

    projects = load_projects()
    for p in projects:
        if p.get('save_path') == save_path:
            projects.remove(p)
    projects.insert(0, {
        'save_path': save_path,
        'photo_folder': photo_folder,
        'survey_path': survey_path,
        'count': copied_count,
        'total': total,
        'created_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    })
    if len(projects) > 20:
        projects = projects[:20]
    save_projects(projects)


@app.route('/')
def index():
    projects = load_projects()
    return render_template('index.html', projects=projects)


@app.route('/sort', methods=['POST'])
def start_sort():
    photo_folder = request.form.get('photo_folder', '').strip()
    save_path = request.form.get('save_path', '').strip()
    survey_path = request.form.get('survey_path', '').strip()

    errors = []
    if not photo_folder:
        errors.append('Укажите путь к папке с фотографиями')
    elif not os.path.isdir(photo_folder):
        errors.append('Указанная папка с фотографиями не существует')

    if not save_path:
        errors.append('Укажите место для сохранения проекта')
    else:
        try:
            os.makedirs(save_path, exist_ok=True)
        except Exception:
            errors.append('Не удалось создать папку для сохранения. Проверьте права доступа')

    if not survey_path:
        errors.append('Укажите путь к файлу обследования')
    elif not os.path.isfile(survey_path):
        errors.append('Указанный файл обследования не найден')
    else:
        try:
            with open(survey_path, 'r', encoding='utf-8-sig') as f:
                f.read(100)
        except Exception:
            errors.append('Не удалось прочитать файл обследования. Проверьте кодировку (UTF-8)')

    if errors:
        return jsonify({'success': False, 'errors': errors}), 400

    job_id = str(uuid.uuid4())
    jobs[job_id] = {
        'status': 'queued',
        'total': 0,
        'processed': 0,
        'copied': 0,
        'error': None
    }

    thread = threading.Thread(
        target=sorting_worker,
        args=(job_id, photo_folder, save_path, survey_path),
        daemon=True
    )
    thread.start()

    return jsonify({'success': True, 'job_id': job_id})


@app.route('/progress/<job_id>')
def progress(job_id):
    def generate():
        last_status = None
        while True:
            job = jobs.get(job_id)
            if job is None:
                yield f'data: {json.dumps({"status": "not_found"})}\n\n'
                break
            data = {
                'status': job.get('status'),
                'total': job.get('total', 0),
                'processed': job.get('processed', 0),
                'copied': job.get('copied', 0),
                'error': job.get('error'),
            }
            current_status = json.dumps(data, ensure_ascii=False)
            if current_status != last_status:
                yield f'data: {current_status}\n\n'
                last_status = current_status
            if job['status'] in ('completed', 'error'):
                break
            time.sleep(0.3)

    return Response(stream_with_context(generate()), mimetype='text/event-stream')


@app.route('/sort/<job_id>')
def sort_page(job_id):
    if job_id not in jobs:
        return render_template('sort.html', job_id=job_id)
    return render_template('sort.html', job_id=job_id)


@app.route('/open-project', methods=['POST'])
def open_project():
    save_path = request.form.get('save_path', '').strip()
    if not save_path or not os.path.isdir(save_path):
        return jsonify({'success': False, 'errors': ['Указанный путь не существует']}), 400
    projects = load_projects()
    for p in projects:
        if p.get('save_path') == save_path:
            return jsonify({'success': True, 'project': p})
    return jsonify({'success': True, 'project': {'save_path': save_path}})


if __name__ == '__main__':
    app.run(debug=True, host='127.0.0.1', port=5000)
