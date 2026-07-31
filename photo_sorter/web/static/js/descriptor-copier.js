/**
 * descriptor-copier.js
 * Клиентский копировщик файлов через File System Access API
 * 
 * Использует дескриптор папки для:
 * 1. Чтения исходных файлов по относительным путям
 * 2. Создания структуры папок назначения
 * 3. Копирования файлов
 */

const DescriptorCopier = {
    // Хранилище дескриптора корневой папки
    rootHandle: null,
    
    // Состояние копирования
    isCopying: false,
    copiedCount: 0,
    totalCount: 0,
    errors: [],
    
    // Callback'и
    onProgress: null,
    onComplete: null,
    onError: null
};

/**
 * Установка корневого дескриптора
 */
DescriptorCopier.setRootHandle = function(handle) {
    this.rootHandle = handle;
};

/**
 * Выполнение копирования по инструкциям
 * @param {Array} instructions - массив инструкций [{source: 'path', destination: 'path'}]
 */
DescriptorCopier.execute = async function(instructions) {
    if (!this.rootHandle) {
        this._triggerError('Не установлен корневой дескриптор');
        return false;
    }
    
    if (this.isCopying) {
        console.warn('Копирование уже выполняется');
        return false;
    }
    
    if (!instructions || instructions.length === 0) {
        console.warn('Нет инструкций для выполнения');
        return false;
    }
    
    this.isCopying = true;
    this.copiedCount = 0;
    this.totalCount = instructions.length;
    this.errors = [];
    
    this._triggerProgress('start', `Начинаем копирование ${instructions.length} файлов...`, 0);
    
    try {
        for (let i = 0; i < instructions.length; i++) {
            const instr = instructions[i];
            
            try {
                await this._copyFile(instr.source, instr.destination);
                this.copiedCount++;
            } catch (err) {
                this.errors.push({
                    source: instr.source,
                    destination: instr.destination,
                    error: err.message
                });
                console.error(`Ошибка копирования ${instr.source} -> ${instr.destination}:`, err);
            }
            
            // Обновляем прогресс
            const percent = Math.round((i + 1) / instructions.length * 100);
            this._triggerProgress('copying', 
                `Копирование: ${this.copiedCount}/${instructions.length}`, 
                percent
            );
        }
        
        this.isCopying = false;
        
        const result = {
            total: this.totalCount,
            copied: this.copiedCount,
            errors: this.errors
        };
        
        this._triggerProgress('complete', `Копирование завершено. Скопировано ${this.copiedCount} файлов`, 100);
        
        if (this.onComplete) {
            this.onComplete(result);
        }
        
        return result;
        
    } catch (err) {
        this.isCopying = false;
        console.error('Ошибка копирования:', err);
        this._triggerError('Ошибка копирования: ' + err.message);
        return false;
    }
};

/**
 * Копирование одного файла
 * @private
 */
DescriptorCopier._copyFile = async function(sourcePath, destPath) {
    if (!this.rootHandle) {
        throw new Error('Корневой дескриптор не установлен');
    }
    
    // 1. Читаем исходный файл
    const sourceHandle = await this._getFileHandle(sourcePath);
    if (!sourceHandle) {
        throw new Error(`Исходный файл не найден: ${sourcePath}`);
    }
    
    const file = await sourceHandle.getFile();
    
    // 2. Создаём целевые папки
    const destParts = destPath.split('/').filter(p => p);
    const fileName = destParts.pop();
    const folderPath = destParts.join('/');
    
    const destFolderHandle = await this._createDirectories(folderPath);
    
    // 3. Создаём целевой файл (с перезаписью)
    let destFileHandle;
    try {
        destFileHandle = await destFolderHandle.getFileHandle(fileName, { create: true });
    } catch (err) {
        // Если файл существует, удаляем его и создаём заново
        try {
            await destFolderHandle.removeEntry(fileName);
            destFileHandle = await destFolderHandle.getFileHandle(fileName, { create: true });
        } catch (removeErr) {
            throw new Error(`Не удалось создать файл ${destPath}: ${removeErr.message}`);
        }
    }
    
    // 4. Записываем данные
    const writable = await destFileHandle.createWritable();
    try {
        await writable.write(file);
        await writable.close();
    } catch (writeErr) {
        await writable.abort();
        throw new Error(`Ошибка записи файла ${destPath}: ${writeErr.message}`);
    }
};

/**
 * Получение дескриптора файла по относительному пути
 * @private
 */
DescriptorCopier._getFileHandle = async function(relativePath) {
    const parts = relativePath.split('/').filter(p => p);
    const fileName = parts.pop();
    
    let currentHandle = this.rootHandle;
    for (const part of parts) {
        try {
            currentHandle = await currentHandle.getDirectoryHandle(part);
        } catch (err) {
            return null;
        }
    }
    
    try {
        return await currentHandle.getFileHandle(fileName);
    } catch (err) {
        return null;
    }
};

/**
 * Создание иерархии папок
 * @private
 */
DescriptorCopier._createDirectories = async function(folderPath) {
    if (!folderPath) {
        return this.rootHandle;
    }
    
    const parts = folderPath.split('/').filter(p => p);
    let currentHandle = this.rootHandle;
    
    for (const part of parts) {
        try {
            currentHandle = await currentHandle.getDirectoryHandle(part, { create: true });
        } catch (err) {
            throw new Error(`Не удалось создать папку ${part}: ${err.message}`);
        }
    }
    
    return currentHandle;
};

/**
 * Триггер прогресса
 * @private
 */
DescriptorCopier._triggerProgress = function(status, message, percent) {
    if (this.onProgress) {
        this.onProgress({ status, message, percent });
    }
};

/**
 * Триггер ошибки
 * @private
 */
DescriptorCopier._triggerError = function(message) {
    if (this.onError) {
        this.onError(message);
    }
};

/**
 * Проверка поддержки API в браузере
 */
DescriptorCopier.isSupported = function() {
    return typeof window.showDirectoryPicker === 'function' &&
           typeof FileSystemDirectoryHandle !== 'undefined';
};

// Экспорт для использования в других скриптах
window.DescriptorCopier = DescriptorCopier;