from rest_framework import serializers

from .models import Job, Question


class QuestionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Question
        fields = [
            "id",
            "question",
            "verify",
            "state",
            "stage",
            "progress",
            "error",
            "result",
            "created",
        ]


class JobListSerializer(serializers.ModelSerializer):
    class Meta:
        model = Job
        fields = [
            "id",
            "kind",
            "filename",
            "state",
            "stage",
            "progress",
            "error",
            "created",
            "updated",
            "context_ready",
        ]


class JobSerializer(JobListSerializer):
    questions = QuestionSerializer(many=True, read_only=True)

    class Meta(JobListSerializer.Meta):
        fields = JobListSerializer.Meta.fields + ["config", "report", "questions"]
