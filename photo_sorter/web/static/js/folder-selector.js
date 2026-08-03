// Выбор папки через серверный диалог
async function selectFolder(inputId) {
  try {
    const response = await fetch('/api/select-folder', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' }
    });
    const data = await response.json();
    if (data.path) {
      document.getElementById(inputId).value = data.path;
      document.getElementById(inputId).classList.remove('error');
      const errorEl = document.getElementById(inputId + '_error');
      if (errorEl) errorEl.classList.remove('visible');
    }
  } catch (err) {
    console.error('Ошибка выбора папки:', err);
  }
}

// Выбор файла через серверный диалог
async function selectFile(inputId) {
  try {
    const response = await fetch('/api/select-file', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' }
    });
    const data = await response.json();
    if (data.path) {
      document.getElementById(inputId).value = data.path;
      document.getElementById(inputId).classList.remove('error');
      const errorEl = document.getElementById(inputId + '_error');
      if (errorEl) errorEl.classList.remove('visible');
    }
  } catch (err) {
    console.error('Ошибка выбора файла:', err);
  }
}