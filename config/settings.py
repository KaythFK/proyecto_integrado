from datetime import timedelta
from pathlib import Path
import os
from dotenv import load_dotenv
from django.core.exceptions import ImproperlyConfigured

load_dotenv()

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent


def lista_env(nombre, por_defecto=''):
    return [valor.strip() for valor in os.getenv(nombre, por_defecto).split(',') if valor.strip()]


# Seguridad: los valores reales van en el archivo .env de cada entorno (ver .env.example).
DEBUG = os.getenv('DEBUG', 'False').strip().lower() in ('1', 'true', 'si', 'sí', 'yes')

SECRET_KEY = os.getenv('SECRET_KEY', '')
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured('Falta SECRET_KEY en el archivo .env (obligatoria con DEBUG=False).')
    from django.core.management.utils import get_random_secret_key
    SECRET_KEY = get_random_secret_key()

ALLOWED_HOSTS = lista_env('ALLOWED_HOSTS', 'localhost,127.0.0.1' if DEBUG else '')
CSRF_TRUSTED_ORIGINS = lista_env('CSRF_TRUSTED_ORIGINS')


# Application definition

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'administracionApp',
    'actividadApp',
    'monitoreoApp',
    'tuboApp',
    'usuariosApp',
    'comunidadApp',
    'django_filters',
    'rest_framework',
    'rest_framework_simplejwt.token_blacklist',
    'drf_spectacular',
    'apiApp',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'config.usuario_actual.UsuarioActualMiddleware',
    'usuariosApp.middleware.CambioClaveObligatorioMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'config.utils.rol_usuario',
                'config.menu.menu_lateral',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'


# Database
# https://docs.djangoproject.com/en/5.2/ref/settings/#databases

DATABASES = {
    'default': {
        'ENGINE': os.getenv('DB_ENGINE'),
        'NAME': os.getenv('DB_NAME'),
        'USER': os.getenv('DB_USER'),
        'PASSWORD': os.getenv('DB_PASSWORD', ''), 
        'HOST': os.getenv('DB_HOST'),
        'PORT': os.getenv('DB_PORT'),
    }
}

if 'mysql' in (DATABASES['default']['ENGINE'] or ''):
    DATABASES['default']['OPTIONS'] = {
        'init_command': "SET default_storage_engine=INNODB, sql_mode='STRICT_TRANS_TABLES'",
    }


# Password validation
# https://docs.djangoproject.com/en/5.2/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


# Internationalization
# https://docs.djangoproject.com/en/5.2/topics/i18n/

LANGUAGE_CODE = 'es-cl'

TIME_ZONE = 'America/Santiago'

USE_I18N = True

USE_TZ = True


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/5.2/howto/static-files/

STATIC_URL = 'static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'

MEDIA_URL = '/media/'
MEDIA_ROOT = os.path.join(BASE_DIR, 'media')
# Default primary key field type
# https://docs.djangoproject.com/en/5.2/ref/settings/#default-auto-field

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Indica a @login_required a qué ruta enviar a los usuarios no autenticados
LOGIN_URL = 'usuariosApp:login'

# URL por defecto a la que redirigir si no hay un parámetro 'next'
LOGIN_REDIRECT_URL = 'inicio'


PASSWORD_RESET_TIMEOUT = 60 * 5


PHPMAILER_SCRIPT = os.getenv('PHPMAILER_SCRIPT', '')


# La caché 'limites' vive en la base de datos (se crea con createcachetable) para que los procesos de
# Gunicorn compartan la cuenta de solicitudes de la API.
CACHES = {
    'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'},
    'limites': {
        'BACKEND': 'django.core.cache.backends.db.DatabaseCache',
        'LOCATION': 'api_limites',
        'OPTIONS': {'MAX_ENTRIES': 10000},
    },
}

# API REST: solo acepta tokens JWT (sin sesión ni cookies), exige autenticación por defecto,
# responde siempre JSON y limita la cantidad de solicitudes para frenar ataques de fuerza bruta.
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework_simplejwt.authentication.JWTAuthentication',
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated',
    ),
    'DEFAULT_RENDERER_CLASSES': (
        'rest_framework.renderers.JSONRenderer',
    ),
    'DEFAULT_PARSER_CLASSES': (
        'rest_framework.parsers.JSONParser',
    ),
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
    'EXCEPTION_HANDLER': 'apiApp.excepciones.manejar_excepcion',
    'DEFAULT_THROTTLE_CLASSES': (
        'apiApp.limites.LimiteAnonimo',
        'apiApp.limites.LimiteUsuario',
        'apiApp.limites.LimitePorAlcance',
    ),
    # Solo Nginx está delante: se toma la IP que agrega Nginx y no la que declare el cliente.
    'NUM_PROXIES': 1,
    'DEFAULT_THROTTLE_RATES': {
        'anon': '30/minute',
        'user': '300/minute',
        'token': '5/minute',
    },
}

# Minutos sin uso tras los que se cierra la sesión, en la web y en la aplicación móvil.
SESION_MINUTOS = int(os.getenv('SESION_MINUTOS', '40'))
JWT_ACCESS_MINUTOS = int(os.getenv('JWT_ACCESS_MINUTOS', '15'))

# El access token dura poco; el refresh token se rota en cada uso y el anterior queda en lista negra.
# El refresh suma la duración del access porque solo se renueva cuando este vence.
SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=JWT_ACCESS_MINUTOS),
    'REFRESH_TOKEN_LIFETIME': timedelta(minutes=SESION_MINUTOS + JWT_ACCESS_MINUTOS),
    'ROTATE_REFRESH_TOKENS': True,
    'BLACKLIST_AFTER_ROTATION': True,
    'UPDATE_LAST_LOGIN': True,
    'ALGORITHM': 'HS256',
    'AUTH_HEADER_TYPES': ('Bearer',),
}

SPECTACULAR_SETTINGS = {
    'TITLE': 'API SGR - Municipalidad de La Serena',
    'DESCRIPTION': (
        'API RESTful del Sistema de Gestión de Resultados. '
        'Para consumir los servicios protegidos, obtener un token en /api/token/ '
        'y registrarlo con el botón Authorize como Bearer.'
    ),
    'VERSION': '1.0.0',
    'SERVE_INCLUDE_SCHEMA': False,
    'SERVE_PERMISSIONS': ['rest_framework.permissions.AllowAny'],
    'SERVE_AUTHENTICATION': [],
    'COMPONENT_SPLIT_REQUEST': True,
    'POSTPROCESSING_HOOKS': [
        'drf_spectacular.hooks.postprocess_schema_enums',
        'apiApp.documentacion.agregar_respuestas_comunes',
    ],
    'SWAGGER_UI_SETTINGS': {'persistAuthorization': True},
}


# Protecciones de producción: solo con DEBUG=False. USAR_HTTPS=False permite probar en el servidor
# antes de tener certificado; con HTTPS activo las cookies viajan solo cifradas.
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_AGE = SESION_MINUTOS * 60
SESSION_SAVE_EVERY_REQUEST = True
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = 'DENY'
SECURE_REFERRER_POLICY = 'same-origin'
if not DEBUG and os.getenv('USAR_HTTPS', 'True').strip().lower() in ('1', 'true', 'si', 'sí', 'yes'):
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = int(os.getenv('SECURE_HSTS_SECONDS', '31536000'))

# HSTS no se extiende a otros subdominios municipales ni se inscribe en la lista de precarga de los navegadores.
SILENCED_SYSTEM_CHECKS = ['security.W005', 'security.W021']
