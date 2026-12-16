from django.urls import include, path

# The React app is served from "/" by WhiteNoise (see WHITENOISE_ROOT).
urlpatterns = [
    path("api/", include("routing.urls")),
]
