# +++++++++++ PYTHONANYWHERE +++++++++++
# Contents of the WSGI file linked from PythonAnywhere's Web tab, e.g.
#     /var/www/<yourname>_pythonanywhere_com_wsgi.py
#
# Copy this file's contents into that file, change PROJECT_DIR below to the
# folder on PythonAnywhere that contains manage.py, save, then hit Reload.
# Everything else (including loading .env) happens in infonusolutions/settings.py.
import os
import sys

PROJECT_DIR = "/home/YOUR_USERNAME/infonusolutions-bills"  # <- folder with manage.py

if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "infonusolutions.settings")

from django.core.wsgi import get_wsgi_application  # noqa: E402

application = get_wsgi_application()
# +++++++++++ /PYTHONANYWHERE +++++++++++
