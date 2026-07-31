import os
import json
import time
from pathlib import Path
from datetime import datetime

from flask import render_template, request, jsonify, Response, stream_with_context, current_app

from photo_sorter.web.app import app
from photo_sorter.core.models import SortConfig
from photo_sorter.core.job_manager import JobManager

PROJECTS_FILE = Path.home() / '.photo_sorter_projects.json'
job_manager = JobManager()


def load_projects():
    if PROJECTS_FILE.exists():
        with open(PROJECTS_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    return []


def save_projects(projects):
    with open(PROJECTS_FILE, 'w', encoding='utf-8') as f:
        json.dump(projects, f, ensure_ascii=False, indent=2)


def normalize_path(path: str) -> str:
    """Нормализует путь"""
    if not path:
        return path
    if path.startswith('~'):
        path = os.path.expanduser(path)
    return os.path.abspath(path)


@app.route('/')
def index():
    projects = load_projects()
    return render_template('index.html', projects=projects)


@app.route('/sort', methods=['POST'])
def start_sort():
    photo_folder = normalize_path(request.form.get('photo_folder', '').strip())
    save_path = normalize_path(request.form.get('save_path', '').strip())
    survey_path = normalize_path(request.form.get('survey_path', '').strip())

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
        ext = os.path.splitext(survey_path)[1].lower()
        if ext in ['.xlsx', '.xls']:
            try:
                import openpyxl
                wb = openpyxl.load_workbook(survey_path, read_only=True)
                wb.close()
            except ImportError:
                errors.append('Для чтения XLSX требуется установить библиотеку openpyxl')
            except Exception as e:
                errors.append(f'Не удалось прочитать XLSX файл: {str(e)}')
        else:
            try:
                with open(survey_path, 'r', encoding='utf-8-sig') as f:
                    f.read(100)
            except Exception:
                errors.append('Не удалось прочитать файл обследования. Проверьте кодировку (UTF-8)')

    if errors:
        return jsonify({'success': False, 'errors': errors}), 400

    config = SortConfig(
        photo_folder=photo_folder,
        save_path=save_path,
        survey_path=survey_path
    )

    job_id = job_manager.create_job(config)
    return jsonify({'success': True, 'job_id': job_id})


@app.route('/progress/<job_id>')
def progress(job_id):
    def generate():
        last_status = None
        attempts = 0
        while True:
            status = job_manager.get_job_status(job_id)
            if status is None:
                yield f'data: {json.dumps({"status": "not_found"})}\n\n'
                break
            
            current_status = json.dumps(status, ensure_ascii=False)
            if current_status != last_status:
                yield f'data: {current_status}\n\n'
                last_status = current_status
            
            if status.get('status') in ('completed', 'error'):
                break
            
            attempts += 1
            if attempts > 300:
                yield f'data: {json.dumps({"status": "timeout"})}\n\n'
                break
            
            time.sleep(0.3)
    
    return Response(stream_with_context(generate()), mimetype='text/event-stream')


@app.route('/sort/<job_id>')
def sort_page(job_id):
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