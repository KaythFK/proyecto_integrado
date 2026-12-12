from rest_framework import serializers

from actividadApp.models import Evidencia
from config.utils import motivo_periodo_cerrado
from tuboApp.models import Compromiso


class CompromisoSerializer(serializers.ModelSerializer):
    codigo_actividad = serializers.CharField(source='id_actividad.codigo_unico', read_only=True)
    solicitud = serializers.CharField(source='id_actividad.solicitud_problema', read_only=True)
    organizacion_nombre = serializers.CharField(source='organizacion.nombre', read_only=True)
    funcionario = serializers.SerializerMethodField(help_text='Nombre del funcionario responsable.')
    estado_progreso = serializers.CharField(read_only=True)
    estado_progreso_texto = serializers.CharField(source='get_estado_progreso_display', read_only=True)
    vencido = serializers.BooleanField(source='esta_vencido', read_only=True)
    aprobada = serializers.SerializerMethodField(help_text='Con una evidencia aprobada ya no se puede modificar.')
    bloqueo_evidencias = serializers.SerializerMethodField(
        help_text='Motivo por el que el período no admite evidencias; vacío si está abierto.')

    class Meta:
        model = Compromiso
        fields = ['id_compromiso', 'id_actividad', 'codigo_actividad', 'solicitud', 'territorio', 'organizacion',
                  'organizacion_nombre', 'id_funcionario', 'funcionario', 'fecha_comprometida', 'fecha_termino',
                  'estado_progreso', 'estado_progreso_texto', 'vencido', 'aprobada', 'bloqueo_evidencias', 'estado']

    def get_funcionario(self, compromiso) -> str:
        return str(compromiso.id_funcionario)

    def get_aprobada(self, compromiso) -> bool:
        return bool(getattr(compromiso.id_actividad, 'aprobada', False))

    def get_bloqueo_evidencias(self, compromiso) -> str:
        return motivo_periodo_cerrado(compromiso.id_actividad)


class ProgresoSerializer(serializers.Serializer):
    estado_progreso = serializers.ChoiceField(choices=Compromiso.OPCIONES_ESTADO_PROGRESO)


class EvidenciaSerializer(serializers.ModelSerializer):
    archivo = serializers.SerializerMethodField(help_text='Nombre del archivo guardado.')
    estado_revision_texto = serializers.CharField(source='get_estado_revision_display', read_only=True)
    estado_revision = serializers.CharField(read_only=True)

    class Meta:
        model = Evidencia
        fields = ['id_evidencia', 'id_actividad', 'archivo', 'fecha', 'estado_revision', 'estado_revision_texto', 'estado']

    def get_archivo(self, evidencia) -> str:
        return evidencia.archivo_foto.name.rsplit('/', 1)[-1] if evidencia.archivo_foto else ''


class EvidenciaEntradaSerializer(serializers.Serializer):
    archivo = serializers.FileField(help_text='Imagen JPG, PNG o WEBP, o documento PDF, de hasta 10 MB.')
