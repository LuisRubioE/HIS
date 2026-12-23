# CASTLE en varios idiomas: decisiones y plan (22 de diciembre de 2026)

Estado: **la fase 1 (español y chino simplificado) se construye desde el 23 de diciembre de 2026**, a petición del
responsable, para todo el sitio y no solo CASTLE. Cómo funciona: `scripts/i18n/README.md`; términos: `scripts/i18n/GLOSSARY.md`.

Cambios respecto al plan de abajo: no hay función `t(clave)` ni se migra pantalla por pantalla. El inglés sigue siendo la
fuente en el servidor, el diario y las pruebas, y `frontend/static/js/i18n.js` traduce lo que la página muestra. Así no se
tocan las partidas en curso. El idioma se elige en las preferencias del jugador y en el registro, no en la cabecera. El
español usa «tú» (vale en España y en América; «usted» era una propuesta, no una decisión del responsable). Los textos de las cartas
están ya en el repositorio, con permiso, y sus traducciones también.

## Decisiones del responsable (22 de diciembre)

- **Fase 1**: español y chino, además del inglés actual, que queda como idioma de reserva.
- **Chino simplificado primero** (la mayoría de los jugadores son de China continental); **tradicional
  después** (hay jugadores de Taiwán). Son catálogos distintos, no una conversión automática.
- **Español neutro**, para España y América Latina: sin voseo ni vosotros en la interfaz («tú» o
  construcciones impersonales), y vocabulario que sirva a ambos lados (evitar «coger», «ordenador», «computadora»
  cuando haya alternativa común).
- **El material de referencia** (traducciones de términos, ediciones impresas) lo aporta el responsable en
  ambos idiomas.

## Por qué el chino desde el principio

Es la prueba de fuego de la interfaz: otra escritura, fuentes que cargar, textos mucho más cortos y cortes de
línea distintos. El español, en cambio, alarga los textos alrededor de un 25 % respecto al inglés. Si la
interfaz aguanta los dos a la vez, aguantará casi cualquier idioma posterior.

## Lo que hay que hacer (orden propuesto)

1. **La infraestructura**: una función `t(clave, datos)` en el navegador, catálogos JSON por idioma
   (`en`, `es`, `zh-Hans`, más adelante `zh-Hant`), plurales con `Intl.PluralRules`, fechas y números con
   `Intl`, el inglés como reserva para la clave que falte, y el idioma elegido en el perfil del usuario.
2. **Una pantalla piloto** en los tres idiomas: el diario de TM, que ya se compone en el navegador a partir de
   datos (`castle-app.js formatLogEntry`).
3. **Migrar pantalla por pantalla**. El grueso del trabajo es sacar las frases del código: `castle-app.js` tiene
   unas 15 000 líneas con textos incrustados.
4. **El servidor**: los mensajes de error y las líneas del diario que hoy se escriben en prosa (por ejemplo el
   texto de un movimiento) pasan a devolver códigos con datos; el navegador los compone en el idioma de quien
   los lee. Cada jugador ve la misma partida en su idioma.
5. **Fuentes CJK**: fuentes del sistema primero (Noto Sans/Serif SC, PingFang, Microsoft YaHei), sin descargar
   varios MB; comprobar la estética de pergamino con una serif china.
6. **CSS con propiedades lógicas** en lo nuevo (`margin-inline-start` y similares), para no cerrar la puerta a
   idiomas de derecha a izquierda.

## Términos del juego

Los jugadores usan las palabras del reglamento que tienen en la mano (CP, impulse, Home card). Un glosario por
idioma y por juego, que siga la edición publicada en ese idioma si existe; si no existe, se decide con el
responsable. Opción de ver el término original al pasar el ratón. No sé todavía qué ediciones impresas existen
en español o chino de cada juego: está por investigar.

## Lo que no entra

- **El chat** no se traduce: es texto de los jugadores.
