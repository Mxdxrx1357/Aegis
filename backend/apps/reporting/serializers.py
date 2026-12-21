from rest_framework import serializers

from .models import ScheduledReport


class ScheduledReportSerializer(serializers.ModelSerializer):
    class Meta:
        model = ScheduledReport
        fields = [
            "id",
            "workspace_id",
            "name",
            "frequency",
            "hour_utc",
            "weekday",
            "recipients",
            "sections",
            "is_active",
            "last_sent_at",
            "next_run_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class ScheduledReportCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    frequency = serializers.ChoiceField(
        choices=ScheduledReport.Frequency.choices, required=False, default="daily"
    )
    hour_utc = serializers.IntegerField(required=False, default=8, min_value=0, max_value=23)
    weekday = serializers.IntegerField(required=False, default=0, min_value=0, max_value=6)
    recipients = serializers.JSONField(required=False)
    sections = serializers.JSONField(required=False)
    is_active = serializers.BooleanField(required=False, default=True)


class ScheduledReportUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120, required=False)
    frequency = serializers.ChoiceField(choices=ScheduledReport.Frequency.choices, required=False)
    hour_utc = serializers.IntegerField(required=False, min_value=0, max_value=23)
    weekday = serializers.IntegerField(required=False, min_value=0, max_value=6)
    recipients = serializers.JSONField(required=False)
    sections = serializers.JSONField(required=False)
    is_active = serializers.BooleanField(required=False)

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError("Provide at least one field to update.")
        return attrs
