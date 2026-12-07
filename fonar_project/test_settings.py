"""Configuración aislada: nunca conecta con la base de Railway.

Uso: python manage.py test --settings=fonar_project.test_settings
"""
import os

os.environ.setdefault('DATABASE_URL', 'sqlite:///:memory:')

from .settings import *  # noqa: F403

DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}
PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']
EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
STORAGES = {'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
            'default': {'BACKEND': 'django.core.files.storage.InMemoryStorage'}}
