/**
 * descriptor-scanner.js
 * Клиентский сканер файлов через File System Access API
 * 
 * Использует дескриптор папки для:
 * 1. Сканирования структуры папок (рекурсивно)
 * 2. Чтения EXIF-метаданных из изображений
 * 3. Отправки метаданных на сервер
 */

// Глобальное состояние
const DescriptorScanner = {
    // Хранилище дескриптора корневой папки
    rootHandle: null,
    
    // Путь к папке с фото (относительный, внутри корня)
    photoSubPath: '',
    
    // Результаты сканирования
    scanResults: [],
    
    // Состояние
    isScanning: false,
    
    // Callback'и
    onProgress: null,
    onComplete: null,
    onError: null
};

/**
 * Выбор корневой папки через браузерный диалог
 * @returns {Promise<FileSystemDirectoryHandle|null>}
 */
DescriptorScanner.selectRootFolder = async function() {
    try {
        if (!window.showDirectoryPicker) {
            throw new Error('File System Access API не поддерживается в этом браузере');
        }
        
        const handle = await window.showDirectoryPicker();
        this.rootHandle = handle;
        
        // Показываем имя папки в UI
        const displayEl = document.getElementById('selectedRootFolder');
        if (displayEl) {
            displayEl.textContent = handle.name;
            displayEl.dataset.rootName = handle.name;
        }
        
        return handle;
    } catch (err) {
        if (err.name === 'AbortError') {
            console.log('Выбор папки отменён пользователем');
            return null;
        }
        console.error('Ошибка выбора папки:', err);
        this._triggerError('Не удалось выбрать папку: ' + err.message);
        return null;
    }
};

/**
 * Сканирование папки с фото
 * @param {string} subPath - относительный путь к папке с фото внутри корня
 * @param {Object} options - настройки сканирования
 */
DescriptorScanner.scanPhotos = async function(subPath = '', options = {}) {
    if (!this.rootHandle) {
        this._triggerError('Не выбрана корневая папка');
        return [];
    }
    
    if (this.isScanning) {
        console.warn('Сканирование уже выполняется');
        return [];
    }
    
    this.isScanning = true;
    this.scanResults = [];
    this.photoSubPath = subPath;
    
    // Настройки по умолчанию
    const config = {
        maxFiles: options.maxFiles || 10000,
        supportedExtensions: options.supportedExtensions || ['.jpg', '.jpeg', '.tiff', '.tif', '.png', '.webp', '.bmp', '.dng', '.cr2', '.nef', '.arw'],
        readExif: options.readExif !== undefined ? options.readExif : true,
        ...options
    };
    
    try {
        // Получаем дескриптор папки с фото
        let photoHandle = this.rootHandle;
        if (subPath) {
            const parts = subPath.split('/').filter(p => p);
            for (const part of parts) {
                try {
                    photoHandle = await photoHandle.getDirectoryHandle(part);
                } catch (err) {
                    throw new Error(`Папка "${part}" не найдена в "${subPath}"`);
                }
            }
        }
        
        this._triggerProgress('scanning', 'Начинаем сканирование...', 0);
        
        // Рекурсивно обходим папку
        const files = [];
        await this._walkDirectory(photoHandle, '', files, config);
        
        this.scanResults = files;
        this.isScanning = false;
        
        this._triggerProgress('complete', `Сканирование завершено. Найдено ${files.length} файлов`, 100);
        
        if (this.onComplete) {
            this.onComplete(files);
        }
        
        return files;
        
    } catch (err) {
        this.isScanning = false;
        console.error('Ошибка сканирования:', err);
        this._triggerError('Ошибка сканирования: ' + err.message);
        return [];
    }
};

/**
 * Рекурсивный обход директории
 * @private
 */
DescriptorScanner._walkDirectory = async function(dirHandle, currentPath, files, config) {
    if (files.length >= config.maxFiles) {
        console.warn('Достигнут лимит файлов:', config.maxFiles);
        return;
    }
    
    try {
        for await (const [name, handle] of dirHandle.entries()) {
            // Проверяем лимит
            if (files.length >= config.maxFiles) break;
            
            const fullPath = currentPath ? `${currentPath}/${name}` : name;
            
            if (handle.kind === 'directory') {
                // Рекурсивный обход подпапки
                await this._walkDirectory(handle, fullPath, files, config);
            } else {
                // Проверяем расширение
                const ext = this._getExtension(name);
                if (!config.supportedExtensions.includes(ext)) continue;
                
                try {
                    const file = await handle.getFile();
                    
                    // Собираем метаданные
                    const fileData = {
                        name: name,
                        relativePath: fullPath,
                        size: file.size,
                        lastModified: file.lastModified,
                        type: file.type || 'image/' + ext.substring(1)
                    };
                    
                    // Читаем EXIF если нужно
                    if (config.readExif) {
                        try {
                            const exifData = await this._readExif(file);
                            fileData.exif = exifData;
                            
                            // Извлекаем дату из EXIF
                            if (exifData && exifData.DateTimeOriginal) {
                                fileData.datetimeOriginal = exifData.DateTimeOriginal;
                            } else if (exifData && exifData.DateTime) {
                                fileData.datetimeOriginal = exifData.DateTime;
                            }
                        } catch (exifErr) {
                            // EXIF не читается — используем дату файла
                            fileData.datetimeOriginal = new Date(file.lastModified).toISOString();
                        }
                    }
                    
                    files.push(fileData);
                    
                    // Обновляем прогресс
                    if (files.length % 10 === 0) {
                        this._triggerProgress('scanning', `Найдено ${files.length} файлов...`, Math.min(files.length / config.maxFiles * 100, 99));
                    }
                    
                } catch (fileErr) {
                    console.warn(`Не удалось прочитать файл ${fullPath}:`, fileErr);
                }
            }
        }
    } catch (err) {
        console.warn(`Ошибка обхода папки ${currentPath}:`, err);
    }
};

/**
 * Чтение EXIF из файла
 * @private
 */
DescriptorScanner._readExif = async function(file) {
    try {
        // Проверяем, загружена ли библиотека exifr
        if (typeof exifr === 'undefined') {
            console.warn('Библиотека exifr не загружена, EXIF не читается');
            return null;
        }
        
        // Читаем EXIF
        const exif = await exifr.parse(file, {
            pick: ['DateTimeOriginal', 'DateTime', 'CreateDate', 'ModifyDate', 
                   'Make', 'Model', 'GPSLatitude', 'GPSLongitude', 
                   'ImageWidth', 'ImageHeight', 'Orientation']
        });
        
        return exif;
    } catch (err) {
        // Если exifr нет или ошибка чтения
        return null;
    }
};

/**
 * Получение расширения файла
 * @private
 */
DescriptorScanner._getExtension = function(filename) {
    const idx = filename.lastIndexOf('.');
    return idx > 0 ? filename.substring(idx).toLowerCase() : '';
};

/**
 * Триггер прогресса
 * @private
 */
DescriptorScanner._triggerProgress = function(status, message, percent) {
    if (this.onProgress) {
        this.onProgress({ status, message, percent });
    }
};

/**
 * Триггер ошибки
 * @private
 */
DescriptorScanner._triggerError = function(message) {
    if (this.onError) {
        this.onError(message);
    }
};

/**
 * Получение результатов сканирования
 */
DescriptorScanner.getResults = function() {
    return this.scanResults;
};

/**
 * Очистка результатов
 */
DescriptorScanner.clearResults = function() {
    this.scanResults = [];
    this.rootHandle = null;
    this.photoSubPath = '';
};

// Экспорт для использования в других скриптах
window.DescriptorScanner = DescriptorScanner;