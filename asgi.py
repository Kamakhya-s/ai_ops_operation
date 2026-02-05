# asgi.py — lightweight ASGI wrapper for an existing Flask WSGI app in main.py
from asgiref.wsgi import WsgiToAsgi

# import the Flask app object from main.py (no changes to main.py required)
from main import app

# wrap the WSGI app as ASGI
asgi_app = WsgiToAsgi(app)