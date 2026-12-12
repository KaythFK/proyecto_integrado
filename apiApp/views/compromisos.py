import uuid
from datetime import date

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Exists, OuterRef
from django.forms.models import model_to_dict
from django.shortcuts import get_object_or_404
from django.urls import path
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiExample, OpenApiParameter, OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from actividadApp.models import Evidencia
from administracionApp.views import registrar_auditoria
from config.utils import actividad_aprobada, puede_modificar_compromiso, validar_actividad_permite_evidencias, validar_imagen_evidencia
from monitoreoApp.services import registrar_incumplimiento, sincronizar_indicadores_actividad
from tuboApp.models import Compromiso

from ..autenticacion import ERROR
from ..permissions import ROLES, permiso_por_roles, roles_de
from ..serializers.compromisos import CompromisoSerializer, EvidenciaEntradaSerializer, EvidenciaSerializer, ProgresoSerializer
from .actividades import actividades_visibles

PermisoCompromisos = permiso_por_roles(lectura=ROLES, escritura=('Administrador', 'Delegado', 'Profesional'))
ESTADO_ACTIVIDAD = {'INGRESADO': 'PENDIENTE', 'PENDIENTE': 'PENDIENTE', 'EN_PROCESO': 'EN_PROCESO', 'REALIZADO': 'FINALIZADA'}


class PaginacionCompromisos(PageNumberPagination):
    page_size = 25
    page_size_query_param = 'tamano'
    max_page_size = 100


EJEMPLO = {
    'id_compromiso': 11, 'id_actividad': 20, 'codigo_actividad': 'ACT-2026-ED392C', 'solicitud': 'Reparar luminaria de la plaza',
    'territorio': 'Por asignar', 'organizacion': 1834, 'organizacion_nombre': 'Junta de Vecinos Los Aromos', 'id_funcionario': 11,
    'funcionario': 'Wenyu Yao', 'fecha_comprometida': '2026-12-10', 'fecha_termino': None, 'estado_progreso': 'EN_PROCESO',
    'estado_progreso_texto': 'En Proceso', 'vencido': False, 'aprobada': False,
    'bloqueo_evidencias': '', 'estado': True,
}
EJEMPLO_EVIDENCIA = {
    'id_evidencia': 31, 'id_actividad': 20, 'archivo': 'ACT-2026-ED392C_20261208_101500_a1b2c3d4.jpg',
    'fecha': '2026-12-08T10:15:00-03:00', 'estado_revision': 'PENDIENTE', 'estado_revision_texto': 'Pendiente', 'estado': True,
}
PAGINA = inline_serializer('PaginaCompromisos', {
    'count': serializers.IntegerField(),
    'next': serializers.URLField(allow_null=True),
    'previous': serializers.URLField(allow_null=True),
    'results': CompromisoSerializer(many=True),
})
NO_AUTENTICADO = OpenApiResponse(ERROR, description='Sin token o con un token vencido.')
SIN_PERMISO = OpenApiResponse(ERROR, description='El perfil del usuario no puede realizar esta acción.')


def compromisos_visibles(usuario):
    """Administrador y Coordinador ven todos; el Delegado, los de su delegación; el Profesional, los suyos."""
    aprobadas = Evidencia.objects.filter(id_actividad=OuterRef('id_actividad'), estado=True, estado_revision='APROBADO')
    compromisos = (
        Compromiso.objects.filter(estado=True)
        .select_related('id_actividad__id_meta__id_periodo', 'organizacion', 'id_funcionario')
        .annotate(actividad_aprobada=Exists(aprobadas))
        .order_by('fecha_comprometida', 'id_compromiso')
    )
    roles = roles_de(usuario)
    if roles & {'Administrador', 'Coordinador'}:
        return compromisos
    profesional = getattr(usuario, 'profesional', None)
    if profesional is None:
        return compromisos.none()
    if 'Delegado' in roles:
        return compromisos.filter(id_funcionario__id_delegacion_id=profesional.id_delegacion_id)
    return compromisos.filter(id_funcionario=profesional)


def datos(compromiso):
    compromiso.id_actividad.aprobada = getattr(compromiso, 'actividad_aprobada', None)
    if compromiso.id_actividad.aprobada is None:
        compromiso.id_actividad.aprobada = actividad_aprobada(compromiso.id_actividad)
    return CompromisoSerializer(compromiso).data


@extend_schema(
    tags=['Compromisos'], summary='Listar compromisos del Tubo', operation_id='compromisos_listar',
    description=(
        'Compromisos activos del Tubo, ordenados por fecha comprometida. Administrador y Coordinador consultan todos, '
        'el Delegado los de su delegación y el Profesional los suyos.'
    ),
    parameters=[
        OpenApiParameter('progreso', OpenApiTypes.STR, enum=['INGRESADO', 'PENDIENTE', 'EN_PROCESO', 'REALIZADO'],
                         description='Filtra por estado de progreso.'),
        OpenApiParameter('periodo', OpenApiTypes.INT, description='Id del período de la meta de la actividad.'),
        OpenApiParameter('page', OpenApiTypes.INT, description='Número de página.'),
        OpenApiParameter('tamano', OpenApiTypes.INT, description='Registros por página (máximo 100).'),
    ],
    responses={200: PAGINA, 400: OpenApiResponse(ERROR, description='Parámetro progreso o período inválido.'),
               401: NO_AUTENTICADO, 403: SIN_PERMISO},
    examples=[OpenApiExample('Compromisos', response_only=True, status_codes=['200'],
                             value={'count': 1, 'next': None, 'previous': None, 'results': [EJEMPLO]})],
)
@api_view(['GET'])
@permission_classes([PermisoCompromisos])
def compromisos_lista(request):
    compromisos = compromisos_visibles(request.user)
    progreso = (request.query_params.get('progreso') or '').upper()
    if progreso:
        if progreso not in dict(Compromiso.OPCIONES_ESTADO_PROGRESO):
            raise ValidationError({'detail': 'El parámetro progreso debe ser INGRESADO, PENDIENTE, EN_PROCESO o REALIZADO.'})
        compromisos = compromisos.filter(estado_progreso=progreso)
    periodo = request.query_params.get('periodo')
    if periodo:
        if not periodo.isdigit():
            raise ValidationError({'detail': 'El parámetro periodo debe ser un número.'})
        compromisos = compromisos.filter(id_actividad__id_meta__id_periodo=periodo)
    paginador = PaginacionCompromisos()
    pagina = paginador.paginate_queryset(compromisos, request)
    return paginador.get_paginated_response([datos(c) for c in pagina])


@extend_schema(
    methods=['GET'], tags=['Compromisos'], summary='Consultar un compromiso', operation_id='compromisos_consultar',
    description='Detalle de un compromiso dentro del alcance del usuario.',
    responses={200: CompromisoSerializer, 401: NO_AUTENTICADO, 403: SIN_PERMISO,
               404: OpenApiResponse(ERROR, description='No existe o está fuera de su alcance.')},
    examples=[OpenApiExample('Compromiso', value=EJEMPLO, response_only=True, status_codes=['200'])],
)
@api_view(['GET'])
@permission_classes([PermisoCompromisos])
def compromiso_detalle(request, pk):
    return Response(datos(get_object_or_404(compromisos_visibles(request.user), pk=pk)))


@extend_schema(
    tags=['Compromisos'], summary='Cambiar el progreso de un compromiso', operation_id='compromisos_progreso',
    description=(
        'Actualiza el progreso del compromiso y de su actividad, y recalcula los indicadores, igual que el Tubo de la web. '
        'No se permite si la actividad está aprobada. Un compromiso REALIZADO solo lo puede cambiar el Delegado o el Administrador.'
    ),
    request=ProgresoSerializer,
    responses={200: CompromisoSerializer, 400: OpenApiResponse(ERROR, description='Estado inválido o actividad aprobada.'),
               401: NO_AUTENTICADO, 403: SIN_PERMISO, 404: OpenApiResponse(ERROR, description='No existe o está fuera de su alcance.')},
    examples=[OpenApiExample('Nuevo estado', value={'estado_progreso': 'EN_PROCESO'}, request_only=True),
              OpenApiExample('Compromiso actualizado', value=EJEMPLO, response_only=True, status_codes=['200'])],
)
@api_view(['POST'])
@permission_classes([PermisoCompromisos])
def compromiso_progreso(request, pk):
    compromiso = get_object_or_404(compromisos_visibles(request.user), pk=pk)
    if not puede_modificar_compromiso(request.user, compromiso):
        raise PermissionDenied('No tiene permiso para modificar este compromiso.')
    if actividad_aprobada(compromiso.id_actividad):
        raise ValidationError({'detail': f'La actividad {compromiso.id_actividad.codigo_unico} ya fue aprobada y no se puede modificar.'})
    roles = roles_de(request.user)
    if compromiso.estado_progreso == 'REALIZADO' and not roles & {'Administrador', 'Coordinador', 'Delegado'}:
        raise ValidationError({'detail': 'El compromiso ya está realizado; solo el Delegado puede modificarlo.'})
    entrada = ProgresoSerializer(data=request.data)
    entrada.is_valid(raise_exception=True)
    nuevo = entrada.validated_data['estado_progreso']

    registrar_incumplimiento(compromiso)
    with transaction.atomic():
        actividad = compromiso.id_actividad
        anterior_compromiso, anterior_actividad = model_to_dict(compromiso), model_to_dict(actividad)
        compromiso.estado_progreso = nuevo
        compromiso.fecha_termino = date.today() if nuevo == 'REALIZADO' else None
        compromiso.save()
        actividad.estado_progreso = ESTADO_ACTIVIDAD[nuevo]
        actividad.save()
        sincronizar_indicadores_actividad(actividad)
        registrar_auditoria(request, 'CAMBIO_PROGRESO', 'Compromiso', compromiso, anterior_compromiso)
        registrar_auditoria(request, 'CAMBIO_PROGRESO', 'Actividad', actividad, anterior_actividad)
    return Response(datos(get_object_or_404(compromisos_visibles(request.user), pk=pk)))


@extend_schema(
    methods=['GET'], tags=['Evidencias'], summary='Listar evidencias de una actividad', operation_id='evidencias_listar',
    description='Evidencias activas de una actividad dentro del alcance del usuario, con su estado de revisión.',
    responses={200: EvidenciaSerializer(many=True), 401: NO_AUTENTICADO, 403: SIN_PERMISO,
               404: OpenApiResponse(ERROR, description='La actividad no existe o está fuera de su alcance.')},
    examples=[OpenApiExample('Evidencias', value=[EJEMPLO_EVIDENCIA], response_only=True, status_codes=['200'])],
)
@extend_schema(
    methods=['POST'], tags=['Evidencias'], summary='Subir una evidencia', operation_id='evidencias_subir',
    description=(
        'Adjunta un archivo a la actividad, enviado como multipart/form-data en el campo archivo. Acepta imágenes JPG, PNG '
        'o WEBP y documentos PDF de hasta 10 MB, y revisa su contenido real. No se permite si la actividad ya tiene una '
        'evidencia aprobada o si su período está vencido o cerrado. La evidencia queda pendiente de revisión del Delegado.'
    ),
    request={'multipart/form-data': EvidenciaEntradaSerializer},
    responses={201: EvidenciaSerializer, 400: OpenApiResponse(ERROR, description='Archivo inválido, actividad ya aprobada o período no abierto.'),
               401: NO_AUTENTICADO, 403: SIN_PERMISO,
               404: OpenApiResponse(ERROR, description='La actividad no existe o está fuera de su alcance.')},
    examples=[OpenApiExample('Evidencia registrada', value=EJEMPLO_EVIDENCIA, response_only=True, status_codes=['201'])],
)
@api_view(['GET', 'POST'])
@parser_classes([MultiPartParser])
@permission_classes([PermisoCompromisos])
def evidencias_actividad(request, pk):
    actividad = get_object_or_404(actividades_visibles(request.user), pk=pk)
    if request.method == 'GET':
        evidencias = Evidencia.objects.filter(id_actividad=actividad, estado=True).order_by('-fecha')
        return Response(EvidenciaSerializer(evidencias, many=True).data)

    entrada = EvidenciaEntradaSerializer(data=request.data)
    entrada.is_valid(raise_exception=True)
    try:
        validar_actividad_permite_evidencias(actividad)
        archivo = validar_imagen_evidencia(entrada.validated_data['archivo'])
    except DjangoValidationError as error:
        raise ValidationError({'archivo': error.messages})

    with transaction.atomic():
        evidencia = Evidencia(
            id_actividad=actividad,
            archivo_foto=archivo,
            estado=True,
            metadatos={
                'codigo_actividad': actividad.codigo_unico,
                'autor': request.user.get_username(),
                'origen': 'Aplicación móvil',
                'lote_id': uuid.uuid4().hex[:8],
                'lote_indice': 1,
                'lote_total': 1,
            },
        )
        evidencia.save()
        registrar_auditoria(request, 'CREACION', 'Evidencia', evidencia)
    return Response(EvidenciaSerializer(evidencia).data, status=status.HTTP_201_CREATED)


rutas = [
    path('compromisos/', compromisos_lista, name='compromisos_lista'),
    path('compromisos/<int:pk>/', compromiso_detalle, name='compromiso_detalle'),
    path('compromisos/<int:pk>/progreso/', compromiso_progreso, name='compromiso_progreso'),
    path('actividades/<int:pk>/evidencias/', evidencias_actividad, name='evidencias_actividad'),
]
