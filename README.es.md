# GitSteam · Descubre proyectos de GitHub a través de sus demos

[Explorar en español](https://gitsteam.51winwin.com/es/?utm_source=github) · [Novedades](https://gitsteam.51winwin.com/es/latest) · [Ranking](https://gitsteam.51winwin.com/es/charts) · [Temas](https://gitsteam.51winwin.com/es/topics) · [English](README.en.md) · [简体中文](README.md) · [Historial de cambios](CHANGELOG.md)

¿Buscas una idea para tu próximo proyecto? En GitSteam puedes empezar por el resultado. Mira cómo [KuroCat](https://gitsteam.51winwin.com/es/projects/kurocat) responde a cada tecla o escucha cómo [Toaster](https://gitsteam.51winwin.com/es/projects/gh-repo-1422602820) convierte una canción en código editable. Cada ficha enlaza al repositorio del autor.

[![Recorrido por el catálogo de GitSteam](docs/media/overview.gif)](docs/media/README.md)

## Cómo usar el catálogo

1. Pulsa ⌘K o Ctrl+K y busca por uso. Prueba «mascota de escritorio», «efectos de sonido» o «lienzo infinito». Puedes omitir las tildes. En [Todos los proyectos](https://gitsteam.51winwin.com/es/#all), combina filtros de uso, acceso y plataforma.
2. Abre una ficha para ver las demos y los primeros pasos disponibles. Los videos, las imágenes y los archivos pertenecen a sus autores. Si el material no se puede reproducir aquí, sigue el enlace original.
3. Pulsa **Descargar** para ver la última versión estable. En **Todas las versiones** puedes elegir una versión anterior o preliminar, consultar los archivos y descargar el código fuente de esa versión. Los archivos se descargan desde GitHub y requieren acceso a su servicio de descargas. No necesitas iniciar sesión.
4. Guarda tus favoritos en **Mis estrellas**. Como visitante se guardan en este navegador. Con una cuenta de GitSteam puedes consultarlos en otros dispositivos.

Las listas solo comparan proyectos del catálogo. En alza compara el aumento de estrellas en aproximadamente un día y usa GitHub Trending si faltan datos. La lista de popularidad usa el total de estrellas en GitHub y las novedades se ordenan por fecha de creación del repositorio. Cada ficha indica cuándo se verificó el número de estrellas. Si GitHub no responde, se conserva la última cifra confirmada.

## Idioma y cuenta

España y América Latina comparten [una edición en español](https://gitsteam.51winwin.com/es/). La [portada](https://gitsteam.51winwin.com/) tiene en cuenta tu elección, la región estimada por la IP y el idioma del navegador. Puedes cambiar de idioma en la cabecera o al iniciar sesión. Si una guía ha cambiado desde su traducción, verás el texto disponible en inglés o un enlace a la fuente. La administración está en chino e inglés. Solo la cuenta vinculada al identificador numérico de GitHub del propietario puede acceder al panel con su sesión habitual.

Al registrarte se guardan una vez la IP y el país y la ciudad estimados. En cuentas anteriores sin esos datos se usa el primer inicio de sesión posterior. La ubicación es aproximada.

Si autorizas la sincronización con GitHub, tus nuevas estrellas también se envían a los repositorios originales durante un máximo de 90 días. El permiso `public_repo` también permite leer y modificar código público. Puedes desactivar la sincronización en tu cuenta. Quitar una estrella en GitSteam solo afecta a GitSteam.

La invitación para darle una estrella a GitSteam solo se aplica a GitHub. Si te registraste con GitHub y no aceptaste la invitación, podrías recibir un recordatorio más al pulsar un enlace de descarga, dar una estrella a otro proyecto o visitar un repositorio. Si la sincronización está desactivada, el botón abre el repositorio. Para guardar GitSteam en Mis estrellas, pulsa la estrella de su ficha.

## Probar en tu equipo

Con Python 3.9 o posterior, ejecuta estos comandos desde una terminal.

```sh
git clone https://github.com/jordanxjason08-ironman/GitSteam.git
cd GitSteam
TRANSLATION_ENABLED=0 python3 -m backend --host 127.0.0.1 --port 4183
```

Abre [el catálogo local en español](http://127.0.0.1:4183/es/). Incluye 16 proyectos de ejemplo. Para configurar el servicio, las pruebas, la sincronización opcional y los datos persistentes, consulta [la documentación técnica](README.en.md).

Las traducciones de la interfaz y de las fichas están en [dist/locales.js](dist/locales.js). El [servidor](backend/seo.py) utiliza el mismo registro para preparar páginas HTML, enlaces entre idiomas, [el mapa del sitio](https://gitsteam.51winwin.com/sitemap.xml) y [el índice para asistentes](https://gitsteam.51winwin.com/llms.txt).
