import os
from flask import Flask
from dotenv import load_dotenv

# Cargamos las variables de entorno desde el archivo .env
load_dotenv()

def create_app():
    app = Flask(__name__)
    
    # Configuraciones básicas de la app
    app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'clave_secreta_super_segura')

    # Importamos y registramos las rutas
    from app.routes import bp as main_bp
    app.register_blueprint(main_bp)

    return app