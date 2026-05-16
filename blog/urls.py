# urls.py (blog) — define as rotas da aplicação blog.
# Este arquivo é incluído pelo urls.py principal com o prefixo /blog/.
# Resultado final das rotas:
#   /blog/                 → PostListView  (lista de posts)
#   /blog/post/<slug>/     → PostDetailView (detalhe de um post)

from django.urls import path
from .views import PostDetailView, PostListView, post_view
from .async_views import async_post_list, async_post_detail, async_post_list_with_external, async_timer

urlpatterns = [
    path('post/', post_view, name='post'),

    # path(rota, view, name) → 'name' permite referenciar a URL no template com {% url 'post_list' %}
    path('', PostListView.as_view(), name='post_list'),

    # <slug:slug> é um conversor de URL: aceita apenas letras, números e hífens.
    # O valor capturado é passado para a view como parâmetro 'slug'.
    path('post/<slug:slug>/', PostDetailView.as_view(), name='post_detail'),

    # Rotas assíncronas — mesma lógica das CBVs acima, mas implementadas com async def.
    # Prefixo 'async/' torna claro que são as versões assíncronas durante o aprendizado.
    path('async/', async_post_list, name='async_post_list'),
    path('async/post/<slug:slug>/', async_post_detail, name='async_post_detail'),

    # View que demonstra asyncio.gather: DB query + httpx em paralelo.
    path('async/external/', async_post_list_with_external, name='async_post_list_with_external'),

    # View com contador de tempo de execução assíncrona.
    path('async/timer/', async_timer, name='async_timer'),
]
