from flask import Flask

app = Flask(__name__)

# Импортируем маршруты
from photo_sorter.web import routes