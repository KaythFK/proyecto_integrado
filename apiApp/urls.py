from django.urls import path, re_path
from drf_spectacular.views import SpectacularAPIView, SpectacularRedocView, SpectacularSwaggerView

from .autenticacion import CerrarSesionView, ObtenerTokenView, RenovarTokenView, mi_perfil
from .excepciones import ruta_no_encontrada
from .views import actividades, afiliaciones, compromisos, delegaciones, organizaciones, profesionales, vecinos

app_name = 'api'

urlpatterns = [
    path('token/', ObtenerTokenView.as_view(), name='token'),
    path('token/refresh/', RenovarTokenView.as_view(), name='token_refresh'),
    path('token/cerrar/', CerrarSesionView.as_view(), name='token_cerrar'),
    path('perfil/', mi_perfil, name='perfil'),
    path('schema/', SpectacularAPIView.as_view(), name='schema'),
    path('swagger/', SpectacularSwaggerView.as_view(url_name='api:schema'), name='swagger'),
    path('redoc/', SpectacularRedocView.as_view(url_name='api:schema'), name='redoc'),
]

urlpatterns += actividades.rutas + compromisos.rutas + profesionales.rutas + delegaciones.rutas
urlpatterns += vecinos.rutas + organizaciones.rutas + afiliaciones.rutas

urlpatterns += [re_path(r'^(?P<ruta>.*)$', ruta_no_encontrada)]
