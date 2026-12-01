from rest_framework import serializers

from actividadApp.models import Actividad
from administracionApp.models import Profesional
from config.utils import actividad_aprobada
from tuboApp.models import Compromiso


class CompromisoResumenSerializer(serializers.ModelSerializer):
    estado_progreso = serializers.CharField(read_only=True)

    class Meta:
        model = Compromiso
        fields = ['id_compromiso', 'territorio', 'fecha_comprometida', 'estado_progreso', 'organizacion', 'estado']


class ActividadSerializer(serializers.ModelSerializer):
    profesional = serializers.SerializerMethodField(help_text='Nombre del profesional responsable.')
    delegacion = serializers.CharField(source='id_profesional.id_delegacion.nombre', read_only=True)
    meta = serializers.CharField(source='id_meta.id_cargo_item.id_item.nombre', read_only=True)
    periodo = serializers.CharField(source='id_meta.id_periodo.nombre', read_only=True)
    organizacion = serializers.SerializerMethodField(help_text='Nombre de la organización comunitaria.')
    vecino = serializers.SerializerMethodField(help_text='Nombre del vecino solicitante; no incluye RUT ni contacto.')
    estado_progreso = serializers.CharField(read_only=True)
    aprobada = serializers.SerializerMethodField(help_text='Con una evidencia aprobada ya no se puede modificar.')
    compromisos = CompromisoResumenSerializer(source='compromiso_set', many=True, read_only=True)

    class Meta:
        model = Actividad
        fields = ['id_actividad', 'codigo_unico', 'fecha_registro', 'fecha_finalizacion', 'fecha_comprometida',
                  'solicitud_problema', 'accion', 'es_coordinacion_preparatoria', 'estado_progreso', 'en_tubo',
                  'id_profesional', 'profesional', 'delegacion', 'id_meta', 'meta', 'periodo',
                  'id_organizacion', 'organizacion', 'solicitante_vecino', 'vecino', 'solicitante_profesional',
                  'aprobada', 'compromisos', 'estado']

    def get_profesional(self, actividad) -> str:
        return str(actividad.id_profesional)

    def get_organizacion(self, actividad) -> str | None:
        return actividad.id_organizacion.nombre if actividad.id_organizacion else None

    def get_vecino(self, actividad) -> str | None:
        vecino = actividad.solicitante_vecino
        return f'{vecino.nombres} {vecino.apellido_paterno}' if vecino else None

    def get_aprobada(self, actividad) -> bool:
        return actividad.aprobada if hasattr(actividad, 'aprobada') else actividad_aprobada(actividad)


class ActividadEscrituraSerializer(serializers.ModelSerializer):
    """Datos que se aceptan al registrar o modificar una actividad. El código y el estado los asigna el sistema."""

    id_profesional = serializers.PrimaryKeyRelatedField(
        queryset=Profesional.objects.all(), required=False,
        help_text='Responsable. Lo indican Administrador y Delegado; el Profesional registra siempre a su nombre.')
    estado_progreso = serializers.ChoiceField(choices=Actividad.OPCIONES_ESTADO_PROGRESO, required=False,
                                              help_text='Al registrar, por defecto PENDIENTE.')

    class Meta:
        model = Actividad
        fields = ['solicitud_problema', 'accion', 'fecha_finalizacion', 'fecha_comprometida',
                  'es_coordinacion_preparatoria', 'estado_progreso', 'en_tubo', 'id_profesional', 'id_meta',
                  'id_organizacion', 'solicitante_vecino', 'solicitante_profesional']
