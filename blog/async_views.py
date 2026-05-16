# async_views.py — views assíncronas usando Django Async Views (Django 3.1+).
#
# Por que async views?
# --------------------
# Views síncronas bloqueiam a thread do servidor enquanto esperam I/O (banco, APIs, arquivos).
# Views assíncronas liberam o event loop durante os awaits, permitindo que o servidor
# atenda outras requisições enquanto espera — melhor throughput com menos threads.
#
# Requisitos:
#   - Servidor ASGI (ex: uvicorn) para aproveitar a concorrência total. Ver asgi.py.
#   - Django ORM assíncrono disponível desde o Django 4.1 (aget, afilter, __aiter__, etc.).
#   - Com servidor WSGI (gunicorn/uWSGI), Django ainda executa async views em thread isolada
#     via async_to_sync — funciona, mas sem ganho de concorrência real.
#
# Diferença frente às CBVs síncronas em views.py:
#   - get_queryset() vira `[p async for p in queryset]` dentro de um `async def`.
#   - Não há herança de ListView/DetailView: escrevemos FBVs (Function-Based Views).
#   - O Django detecta automaticamente que a view é async pelo tipo `coroutine`.

import asyncio

import httpx
from django.http import Http404
from django.shortcuts import render

from .models import Post, PostStatus

# URL base da API externa usada como exemplo de I/O HTTP assíncrono.
# JSONPlaceholder é uma API pública de teste sem autenticação.
EXTERNAL_API_URL = 'https://jsonplaceholder.typicode.com'


async def async_post_list(request):
    """
    Lista todos os posts publicados de forma assíncrona.

    Equivalente assíncrono de PostListView (views.py).

    O Django ORM suporta iteração assíncrona via __aiter__ desde o Django 4.1.
    A list comprehension abaixo é equivalente ao síncrono list(queryset),
    mas libera o event loop durante cada chunk de dados retornado pelo banco.
    """
    # select_related('author')               → JOIN com User (evita N+1 queries)
    # prefetch_related('categories', 'tags') → queries separadas otimizadas para M2M
    # [p async for p in qs]                  → itera o queryset de forma assíncrona e retorna list
    posts = [
        p async for p in (
            Post.objects
            .filter(status=PostStatus.PUBLISHED)
            .select_related('author')
            .prefetch_related('categories', 'tags')
        )
    ]

    # render() é síncrono mas não faz I/O — apenas renderiza o template em memória.
    # É seguro chamá-lo em async views: não bloqueia o event loop.
    return render(request, 'blog/post_list.html', {'posts': posts})


async def async_post_detail(request, slug):
    """
    Exibe o detalhe de um post publicado identificado pelo slug.

    Equivalente assíncrono de PostDetailView (views.py).

    aget() — versão assíncrona de get(): busca um único objeto ou lança DoesNotExist.
    """
    try:
        # aget() é o equivalente assíncrono de .get(): faz a query de forma não-bloqueante.
        # Filtramos por slug E status=PUBLISHED para garantir que rascunhos retornem 404.
        post = await (
            Post.objects
            .filter(status=PostStatus.PUBLISHED, slug=slug)
            .select_related('author')
            .prefetch_related('categories', 'tags', 'comments__author')
            .aget()
        )
    except Post.DoesNotExist:
        raise Http404('Post não encontrado.')

    # Buscamos apenas comentários aprovados de forma assíncrona.
    comments = [
        c async for c in (
            post.comments
            .filter(is_approved=True)
            .select_related('author')
        )
    ]

    return render(request, 'blog/post_detail.html', {'post': post, 'comments': comments})


async def _fetch_external_posts(client: httpx.AsyncClient) -> list[dict]:
    """
    Busca posts de uma API externa usando httpx.AsyncClient.

    httpx.AsyncClient é o equivalente assíncrono de requests.Session.
    Ao usar `await client.get(...)`, a coroutine fica suspensa enquanto aguarda
    a resposta HTTP — liberando o event loop para outras coroutines progredirem.

    Retorna lista vazia em caso de falha para não derrubar a view principal.
    """
    try:
        response = await client.get(f'{EXTERNAL_API_URL}/posts', params={'_limit': 5})
        response.raise_for_status()
        return response.json()
    except httpx.HTTPError:
        return []


async def async_timer(request):
    """
    View assíncrona com contador de tempo de execução.

    Demonstra como medir o tempo total de uma view async, incluindo
    o tempo gasto em I/O (await asyncio.sleep simula uma operação lenta,
    como uma query pesada ou chamada HTTP).

    asyncio.get_event_loop().time() — relógio monotônico do event loop, ideal para
    medir intervalos dentro de coroutines. Retorna segundos em float.

    Em produção, substitua o sleep pela operação real (query, HTTP, etc.)
    e elapsed_ms no contexto do template refletirá o tempo real de I/O.
    """
    start = asyncio.get_event_loop().time()

    # Simula operação assíncrona lenta (ex: query complexa, chamada HTTP).
    # Em produção, substituir pelo await real.
    await asyncio.sleep(0.1)

    elapsed_ms = (asyncio.get_event_loop().time() - start) * 1000

    return render(request, 'async_timer.html', {
        'elapsed_ms': round(elapsed_ms, 2),
    })


async def async_post_list_with_external(request):
    """
    Lista posts do banco E busca posts de uma API externa em paralelo.

    asyncio.gather() — executa múltiplas coroutines SIMULTANEAMENTE no mesmo event loop.

    Sem gather, cada await seria sequencial:
        posts = await db_query()      # espera 100ms
        ext   = await http_call()     # espera 200ms → total 300ms

    Com gather, ambas rodam em paralelo:
        posts, ext = await asyncio.gather(db_query(), http_call())  # total ~200ms

    Esse é o principal benefício das async views com ASGI:
    enquanto aguarda o banco, o servidor não fica ocioso — processa o HTTP e vice-versa.
    """
    db_queryset = (
        Post.objects
        .filter(status=PostStatus.PUBLISHED)
        .select_related('author')
        .prefetch_related('categories', 'tags')
    )

    # Coroutine para coletar o queryset como lista (precisa ser coroutine para o gather)
    async def fetch_posts_from_db():
        return [p async for p in db_queryset]

    # httpx.AsyncClient deve ser usado como context manager para garantir
    # que a conexão HTTP seja fechada corretamente ao fim da view.
    async with httpx.AsyncClient() as client:
        # gather() dispara as duas coroutines ao mesmo tempo e aguarda ambas terminarem.
        # A ordem dos resultados corresponde à ordem dos argumentos.
        posts, external_posts = await asyncio.gather(
            fetch_posts_from_db(),
            _fetch_external_posts(client),
        )

    return render(request, 'blog/post_list.html', {
        'posts': posts,
        'external_posts': external_posts,
    })
