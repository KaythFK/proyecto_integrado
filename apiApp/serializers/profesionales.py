from django.contrib.auth.models import Group
from rest_framework import serializers

from administracionApp.models import Cargo, Delegacion, Profesional
from usuariosApp.models import rol_principal


class ProfesionalPublicoSerializer(serializers.ModelSerializer):
    """Vista de los demás perfiles: sin RUT, correo ni teléfono."""

    cargo = serializers.CharField(source='id_cargo.nombre', read_only=True)
    delegacion = serializers.CharField(source='id_delegacion.nombre', read_only=True)

    class Meta:
        model = Profesional
        fields = ['id_profesional', 'nombres', 'apellido_paterno', 'apellido_materno',
                  'id_cargo', 'cargo', 'id_delegacion', 'delegacion', 'estado']


class ProfesionalCompletoSerializer(ProfesionalPublicoSerializer):
    """Vista del Administrador: incluye RUT, contacto y rol. Nunca incluye la contraseña."""

    rol = serializers.SerializerMethodField(help_text='Rol del profesional en el SGR.')

    class Meta(ProfesionalPublicoSerializer.Meta):
        fields = ['id_profesional', 'rut', 'nombres', 'apellido_paterno', 'apellido_materno', 'telefono', 'correo',
                  'id_cargo', 'cargo', 'id_delegacion', 'delegacion', 'rol', 'estado']

    def get_rol(self, profesional) -> str | None:
        grupo = rol_principal(profesional.usuario) if profesional.usuario else None
        return grupo.name if grupo else None


class ProfesionalEscrituraSerializer(serializers.ModelSerializer):
    """Datos que se aceptan al registrar o modificar un profesional. El estado solo cambia con DELETE."""

    rut = serializers.CharField(max_length=12, help_text='RUT con dígito verificador. Se guarda como 12.345.678-9.')
    nombres = serializers.CharField(max_length=100)
    apellido_paterno = serializers.CharField(max_length=60)
    apellido_materno = serializers.CharField(max_length=60, required=False, allow_blank=True, allow_null=True)
    telefono = serializers.CharField(max_length=45, required=False, allow_blank=True, allow_null=True)
    correo = serializers.EmailField(max_length=150, help_text='Correo institucional; es también el nombre de usuario.')
    rol = serializers.SlugRelatedField(slug_field='name', queryset=Group.objects.all(),
                                       help_text='Nombre de un rol activo, por ejemplo Profesional.')
    id_cargo = serializers.PrimaryKeyRelatedField(queryset=Cargo.objects.all())
    id_delegacion = serializers.PrimaryKeyRelatedField(queryset=Delegacion.objects.all())

    class Meta:
        model = Profesional
        fields = ['rut', 'nombres', 'apellido_paterno', 'apellido_materno', 'telefono', 'correo',
                  'rol', 'id_cargo', 'id_delegacion']

    def validate_correo(self, valor):
        correo = valor.strip().lower()
        existentes = Profesional.objects.filter(correo__iexact=correo)
        if self.instance is not None:
            existentes = existentes.exclude(pk=self.instance.pk)
        if existentes.exists():
            raise serializers.ValidationError('Este correo ya está en uso por otro profesional.')
        return correo
