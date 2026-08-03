import os
import json
import time
import shutil
from pathlib import Path
from datetime import datetime
import tkinter as tk
from tkinter import filedialog
import threading


from flask import render_template, request, jsonify, Response, stream_with_context

from photo_sorter.web.app import app
from photo_sorter.core.models import SortConfig
from photo_sorter.core.job_manager import JobManager
from photo_sorter.core.sorter import PhotoSorter
from photo_sorter.core.survey_parser import SurveyParser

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

    # Валидация photo_folder
    if not photo_folder:
        errors.append('Укажите путь к папке с фотографиями')
    elif not os.path.isdir(photo_folder):
        errors.append('Указанная папка с фотографиями не существует')

    # Валидация save_path
    if not save_path:
        errors.append('Укажите место для сохранения проекта')
    else:
        try:
            os.makedirs(save_path, exist_ok=True)
        except Exception:
            errors.append('Не удалось создать папку для сохранения. Проверьте права доступа')

    # Валидация survey_path (только DOCX)
    if not survey_path:
        errors.append('Укажите путь к файлу обследования (DOCX)')
    elif not os.path.isfile(survey_path):
        errors.append('Указанный файл обследования не найден')
    else:
        ext = os.path.splitext(survey_path)[1].lower()
        if ext != '.docx':
            errors.append('Поддерживается только формат DOCX. Пожалуйста, выберите файл .docx')
        else:
            # Проверяем, что файл читается
            try:
                from docx import Document
                doc = Document(survey_path)
                # Проверяем, что есть хоть одна таблица
                if not doc.tables:
                    errors.append('DOCX файл не содержит таблиц с данными')
                doc = None  # освобождаем память
            except ImportError:
                errors.append('Для чтения DOCX требуется установить библиотеку python-docx')
            except Exception as e:
                errors.append(f'Не удалось прочитать DOCX файл: {str(e)}')

    if errors:
        return jsonify({'success': False, 'errors': errors}), 400

    # Создаём конфиг и запускаем сортировку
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
            if attempts > 300:  # ~90 секунд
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


@app.route('/api/analyze', methods=['POST'])
def analyze_survey():
    """
    API для анализа DOCX без сортировки
    Принимает: { "survey_path": "/path/to/file.docx" }
    Возвращает: { "main_name", "main_date", "mappings", "errors", "warnings" }
    """
    data = request.get_json()
    if not data or 'survey_path' not in data:
        return jsonify({'error': 'Не указан путь к файлу'}), 400
    
    survey_path = normalize_path(data['survey_path'])
    if not os.path.isfile(survey_path):
        return jsonify({'error': 'Файл не найден'}), 404
    
    ext = os.path.splitext(survey_path)[1].lower()
    if ext != '.docx':
        return jsonify({'error': 'Поддерживается только DOCX'}), 400
    
    try:
        parser = SurveyParser(survey_path)
        main_name, main_date, mappings = parser.parse()
        
        return jsonify({
            'success': True,
            'main_name': main_name,
            'main_date': main_date,
            'mappings': mappings,
            'total_objects': len(set(m['object'] for m in mappings)),
            'total_files': sum(len(m['source_files']) for m in mappings)
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/select-folder', methods=['POST'])
def select_folder():
    """Открывает диалог выбора папки через tkinter"""
    def _select():
        root = tk.Tk()
        root.withdraw()
        root.attributes('-topmost', True)
        path = filedialog.askdirectory(title="Выберите папку с фотографиями")
        root.destroy()
        return path
    
    result = {}
    def run_dialog():
        result['path'] = _select()
    
    thread = threading.Thread(target=run_dialog)
    thread.start()
    thread.join()
    
    return jsonify({'path': result.get('path', '')})


@app.route('/api/select-file', methods=['POST'])
def select_file():
    """Открывает диалог выбора файла через tkinter"""
    def _select():
        root = tk.Tk()
        root.withdraw()
        root.attributes('-topmost', True)
        path = filedialog.askopenfilename(
            title="Выберите файл обследования",
            filetypes=[
                ("Документы Word", "*.docx"),
                ("CSV файлы", "*.csv"),
                ("Все файлы", "*.*")
            ]
        )
        root.destroy()
        return path
    
    result = {}
    def run_dialog():
        result['path'] = _select()
    
    thread = threading.Thread(target=run_dialog)
    thread.start()
    thread.join()
    
    return jsonify({'path': result.get('path', '')})