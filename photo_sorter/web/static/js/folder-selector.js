async function selectFolder(inputId) {
  try {
    const dirHandle = await window.showDirectoryPicker();
    document.getElementById(inputId).value = dirHandle.name;
    document.getElementById(inputId).dataset.fullPath = dirHandle.name;
    document.getElementById(inputId).classList.remove('error');
    const errorEl = document.getElementById(inputId + '_error');
    if (errorEl) errorEl.classList.remove('visible');
  } catch (err) {
    if (err.name !== 'AbortError') {
      console.error('Ошибка выбора папки:', err);
    }
  }
}

async function selectFile(inputId) {
  try {
    const [fileHandle] = await window.showOpenFilePicker({
      types: [{
        description: 'CSV файлы',
        accept: { 'text/csv': ['.csv'] }
      }]
    });
    const file = await fileHandle.getFile();
    document.getElementById(inputId).value = file.name;
    document.getElementById(inputId).dataset.fullPath = file.name;
    document.getElementById(inputId).classList.remove('error');
    const errorEl = document.getElementById(inputId + '_error');
    if (errorEl) errorEl.classList.remove('visible');
  } catch (err) {
    if (err.name !== 'AbortError') {
      console.error('Ошибка выбора файла:', err);
    }
  }
}