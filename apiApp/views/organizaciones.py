from django.db import transaction
from django.db.models import Q
from django.forms.models import model_to_dict
from django.shortcuts import get_object_or_404
from django.urls import path, reverse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import (
    OpenApiExample,
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
    inline_serializer,
)
from rest_framework import serializers, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

from administracionApp.models import Profesional
from comunidadApp.models import OrganizacionComunitaria

from ..autenticacion import ERROR
from ..permissions import ROLES, delegacion_de, es_administrador, permiso_por_roles
from ..serializers.organizaciones import (
    OrganizacionComunitariaEscrituraSerializer,
    OrganizacionComunitariaSerializer,
)

PermisoOrganizaciones = permiso_por_roles(
    lectura=ROLES,
    escritura=('Administrador', 'Profesional'),
)


class PaginacionOrganizaciones(PageNumberPagination):
    page_size = 25
    page_size_query_param = 'tamano'
    max_page_size = 100


def _registrar_auditoria_api(request, evento, objeto_instancia, datos_anteriores=None):
    """Registra auditoría si el usuario autenticado tiene perfil de Profesional asociado."""
    try:
        profesional_actual = Profesional.objects.filter(usuario=request.user).first()
        if profesional_actual is None:
            return
        from administracionApp.views import registrar_auditoria
        registrar_auditoria(request, evento, 'OrganizacionComunitaria', objeto_instancia, datos_anteriores)
    except Exception:
        pass


def _queryset_organizaciones_usuario(request):
    """
    Si el usuario es Delegado, limita estrictamente a su delegación.
    Para otros roles habilitados, retorna todas las organizaciones.
    """
    queryset = OrganizacionComunitaria.objects.select_related(
        'id_delegacion',
        'organizacion_matriz',
    ).order_by('nombre', 'id_organizacion')

    if es_administrador(request.user):
        return queryset

    delegacion = delegacion_de(request.user)
    if delegacion is not None:
        return queryset.filter(id_delegacion=delegacion)

    # Si es Delegado sin delegación asignada, no debe ver registros de otras delegaciones
    if request.user.groups.filter(name='Delegado').exists():
        return queryset.none()

    return queryset


def _validar_acceso_delegacion_escritura(request, delegacion_objetivo):
    """Impide que un Delegado cree o modifique organizaciones fuera de su delegación."""
    if es_administrador(request.user):
        return
    if request.user.groups.filter(name='Delegado').exists():
        delegacion_usuario = delegacion_de(request.user)
        if delegacion_usuario is None:
            raise PermissionDenied('Su usuario Delegado no tiene una delegación asignada.')
        if delegacion_objetivo is None or delegacion_objetivo.pk != delegacion_usuario.pk:
            raise PermissionDenied('Solo puede gestionar organizaciones de su propia delegación.')


EJEMPLO_ORG_LECTURA = {
    'id_organizacion': 4,
    'nombre': 'Junta de Vecinos Las Compañías',
    'tipo': 'TERRITORIAL',
    'subtipo': 'JUNTA_VECINOS',
    'direccion': 'Av. Guillermo Ulriksen 1200',
    'territorio': 'UV-12',
    'socios_activos': 85,
    'fecha_formacion': '2015-05-10',
    'fecha_inscripcion_reg_date': '2015-06-01',
    'n_reg_pj': 'PJ-450',
    'n_reg_dir': 'DIR-102',
    'id_delegacion': 2,
    'delegacion_nombre': 'Las Compañías',
    'organizacion_matriz': None,
    'organizacion_matriz_nombre': None,
    'estado': True,
}

EJEMPLO_ORG_ENTRADA = {
    'nombre': 'Club Deportivo Central',
    'tipo': 'FUNCIONAL',
    'subtipo': 'CLUB_DEPORTIVO',
    'direccion': 'Calle Prat 450',
    'territorio': 'Centro',
    'socios_activos': 40,
    'fecha_formacion': '2020-03-15',
    'fecha_inscripcion_reg_date': '2020-04-02',
    'n_reg_pj': 'PJ-980',
    'n_reg_dir': 'DIR-310',
    'id_delegacion': 1,
    'organizacion_matriz': None,
}

EJEMPLO_ERROR_ORG = OpenApiExample(
    'Datos inválidos',
    response_only=True,
    status_codes=['400'],
    value={
        'error': True,
        'codigo': 400,
        'mensaje': 'La solicitud tiene datos inválidos.',
        'detalle': {'nombre': ['El campo nombre no puede quedar vacío.']},
    },
)

PAGINA_ORG = inline_serializer('PaginaOrganizaciones', {
    'count': serializers.IntegerField(),
    'next': serializers.URLField(allow_null=True),
    'previous': serializers.URLField(allow_null=True),
    'results': OrganizacionComunitariaSerializer(many=True),
})

NO_AUTENTICADO = OpenApiResponse(ERROR, description='Sin token o con un token vencido.')
SIN_PERMISO = OpenApiResponse(ERROR, description='El perfil del usuario no puede realizar esta acción.')
NO_EXISTE = OpenApiResponse(ERROR, description='No existe una organización comunitaria con ese id.')


@extend_schema(
    methods=['GET'],
    tags=['Organizaciones Comunitarias'],
    summary='Listar organizaciones comunitarias',
    operation_id='organizaciones_listar',
    description=(
        'Lista paginada de organizaciones comunitarias (25 por página). '
        'Si el usuario tiene rol Delegado, solo retorna las organizaciones de su delegación.'
    ),
    parameters=[
        OpenApiParameter('q', OpenApiTypes.STR, description='Busca por nombre, territorio, N° PJ o subtipo.'),
        OpenApiParameter(
            'estado',
            OpenApiTypes.STR,
            enum=['activos', 'inactivos', 'todos'],
            description='Filtra por estado. Por defecto, activos.',
        ),
        OpenApiParameter('page', OpenApiTypes.INT, description='Número de página.'),
        OpenApiParameter('tamano', OpenApiTypes.INT, description='Registros por página (máximo 100).'),
    ],
    responses={200: PAGINA_ORG, 400: OpenApiResponse(ERROR, description='Parámetro inválido.'), 401: NO_AUTENTICADO, 403: SIN_PERMISO},
    examples=[
        OpenApiExample('Organización listada', value=EJEMPLO_ORG_LECTURA, response_only=True, status_codes=['200']),
    ],
)
@extend_schema(
    methods=['POST'],
    tags=['Organizaciones Comunitarias'],
    summary='Registrar una organización comunitaria',
    operation_id='organizaciones_registrar',
    description='Registra una organización comunitaria activa. Solo Administrador y Profesional.',
    request=OrganizacionComunitariaEscrituraSerializer,
    responses={
        201: OrganizacionComunitariaSerializer,
        400: OpenApiResponse(ERROR, description='Datos inválidos.'),
        401: NO_AUTENTICADO,
        403: SIN_PERMISO,
    },
    examples=[
        OpenApiExample('Nueva organización', value=EJEMPLO_ORG_ENTRADA, request_only=True),
        OpenApiExample('Organización creada', value=EJEMPLO_ORG_LECTURA, response_only=True, status_codes=['201']),
        EJEMPLO_ERROR_ORG,
    ],
)
@api_view(['GET', 'POST'])
@permission_classes([PermisoOrganizaciones])
def organizaciones_lista(request):
    if request.method == 'GET':
        organizaciones = _queryset_organizaciones_usuario(request)
        estado = (request.query_params.get('estado') or 'activos').lower()
        if estado == 'activos':
            organizaciones = organizaciones.filter(estado=True)
        elif estado == 'inactivos':
            organizaciones = organizaciones.filter(estado=False)
        elif estado != 'todos':
            return Response(
                {
                    'error': True,
                    'codigo': 400,
                    'mensaje': 'El parámetro estado debe ser activos, inactivos o todos.',
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        consulta = (request.query_params.get('q') or '').strip()
        if consulta:
            organizaciones = organizaciones.filter(
                Q(nombre__icontains=consulta)
                | Q(territorio__icontains=consulta)
                | Q(n_reg_pj__icontains=consulta)
                | Q(subtipo__icontains=consulta)
            ).distinct()

        paginador = PaginacionOrganizaciones()
        pagina = paginador.paginate_queryset(organizaciones, request)
        datos = OrganizacionComunitariaSerializer(pagina, many=True).data
        return paginador.get_paginated_response(datos)

    entrada = OrganizacionComunitariaEscrituraSerializer(data=request.data)
    entrada.is_valid(raise_exception=True)

    delegacion_objetivo = entrada.validated_data.get('id_delegacion')
    if request.user.groups.filter(name='Delegado').exists() and not es_administrador(request.user):
        delegacion_usuario = delegacion_de(request.user)
        if delegacion_usuario is None:
            raise PermissionDenied('Su usuario Delegado no tiene una delegación asignada.')
        if delegacion_objetivo is None:
            delegacion_objetivo = delegacion_usuario
        else:
            _validar_acceso_delegacion_escritura(request, delegacion_objetivo)

    with transaction.atomic():
        organizacion = entrada.save(id_delegacion=delegacion_objetivo, estado=True)
        _registrar_auditoria_api(request, 'CREACION', organizacion)

    ubicacion = reverse('api:organizacion_detalle', args=[organizacion.pk])
    return Response(
        OrganizacionComunitariaSerializer(organizacion).data,
        status=status.HTTP_201_CREATED,
        headers={'Location': ubicacion},
    )


@extend_schema(
    methods=['GET'],
    tags=['Organizaciones Comunitarias'],
    summary='Consultar una organización comunitaria',
    operation_id='organizaciones_consultar',
    description='Obtiene el detalle de una organización comunitaria (sujeta al alcance de delegación del usuario).',
    responses={200: OrganizacionComunitariaSerializer, 401: NO_AUTENTICADO, 403: SIN_PERMISO, 404: NO_EXISTE},
    examples=[
        OpenApiExample('Detalle organización', value=EJEMPLO_ORG_LECTURA, response_only=True, status_codes=['200']),
    ],
)
@extend_schema(
    methods=['PUT'],
    tags=['Organizaciones Comunitarias'],
    summary='Modificar una organización comunitaria',
    operation_id='organizaciones_modificar',
    description='Actualiza los datos de una organización comunitaria existente. Solo Administrador y Profesional.',
    request=OrganizacionComunitariaEscrituraSerializer,
    responses={
        200: OrganizacionComunitariaSerializer,
        400: OpenApiResponse(ERROR, description='Datos inválidos.'),
        401: NO_AUTENTICADO,
        403: SIN_PERMISO,
        404: NO_EXISTE,
    },
    examples=[
        OpenApiExample('Actualizar organización', value=EJEMPLO_ORG_ENTRADA, request_only=True),
        OpenApiExample('Organización actualizada', value=EJEMPLO_ORG_LECTURA, response_only=True, status_codes=['200']),
        EJEMPLO_ERROR_ORG,
    ],
)
@extend_schema(
    methods=['DELETE'],
    tags=['Organizaciones Comunitarias'],
    summary='Desactivar una organización comunitaria',
    operation_id='organizaciones_desactivar',
    description='Borrado lógico: deja la organización comunitaria inactiva (estado=False) conservando su historial. Solo Administrador y Profesional.',
    responses={
        200: inline_serializer(
            'OrganizacionDesactivada',
            {
                'mensaje': serializers.CharField(),
                'organizacion': OrganizacionComunitariaSerializer(),
            },
        ),
        401: NO_AUTENTICADO,
        403: SIN_PERMISO,
        404: NO_EXISTE,
    },
    examples=[
        OpenApiExample(
            'Organización desactivada',
            response_only=True,
            status_codes=['200'],
            value={
                'mensaje': 'Organización comunitaria desactivada. Su historial se conserva.',
                'organizacion': EJEMPLO_ORG_LECTURA,
            },
        ),
    ],
)
@api_view(['GET', 'PUT', 'DELETE'])
@permission_classes([PermisoOrganizaciones])
def organizacion_detalle(request, pk):
    organizacion = get_object_or_404(_queryset_organizaciones_usuario(request), pk=pk)

    if request.method == 'GET':
        return Response(OrganizacionComunitariaSerializer(organizacion).data)

    if request.method == 'PUT':
        _validar_acceso_delegacion_escritura(request, organizacion.id_delegacion)
        entrada = OrganizacionComunitariaEscrituraSerializer(organizacion, data=request.data)
        entrada.is_valid(raise_exception=True)

        delegacion_objetivo = entrada.validated_data.get(
            'id_delegacion',
            organizacion.id_delegacion,
        )
        _validar_acceso_delegacion_escritura(request, delegacion_objetivo)

        with transaction.atomic():
            anterior = model_to_dict(organizacion)
            organizacion = entrada.save(id_delegacion=delegacion_objetivo)
            _registrar_auditoria_api(request, 'EDICION', organizacion, anterior)

        return Response(OrganizacionComunitariaSerializer(organizacion).data)

    # DELETE -> borrado lógico
    _validar_acceso_delegacion_escritura(request, organizacion.id_delegacion)
    if not organizacion.estado:
        return Response(
            {
                'mensaje': 'La organización comunitaria ya estaba desactivada.',
                'organizacion': OrganizacionComunitariaSerializer(organizacion).data,
            }
        )

    with transaction.atomic():
        anterior = model_to_dict(organizacion)
        organizacion.estado = False
        organizacion.save(update_fields=['estado'])
        _registrar_auditoria_api(request, 'CAMBIO_ESTADO', organizacion, anterior)

    return Response(
        {
            'mensaje': 'Organización comunitaria desactivada. Su historial se conserva.',
            'organizacion': OrganizacionComunitariaSerializer(organizacion).data,
        }
    )


rutas = [
    path('organizaciones/', organizaciones_lista, name='organizaciones_lista'),
    path('organizaciones/<int:pk>/', organizacion_detalle, name='organizacion_detalle'),
]