from django.core.cache import caches
from django.utils.connection import ConnectionProxy
from rest_framework.throttling import AnonRateThrottle, ScopedRateThrottle, UserRateThrottle

# Caché en la base de datos: todos los procesos de Gunicorn comparten la misma cuenta.
limites = ConnectionProxy(caches, 'limites')


class LimiteAnonimo(AnonRateThrottle):
    cache = limites


class LimiteUsuario(UserRateThrottle):
    cache = limites


class LimitePorAlcance(ScopedRateThrottle):
    cache = limites
