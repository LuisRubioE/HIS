# CASTLE en varios idiomas: decisiones y plan (22 de diciembre de 2026)

Estado: **pensado, no construido**. El responsable pidió pensarlo y no empezarlo todavía; se empieza
cuando terminen las dos partidas importantes en curso y lo pida.

## Decisiones del responsable (22 de diciembre)

- **Fase 1**: español y chino, además del inglés actual, que queda como idioma de reserva.
- **Chino simplificado primero** (la mayoría de los jugadores son de China continental); **tradicional
  después** (hay jugadores de Taiwán). Son catálogos distintos, no una conversión automática.
- **Español neutro**, para España y América Latina: sin voseo ni vosotros en la interfaz (usted o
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

- **Los textos de las cartas** no van al repositorio público, en ningún idioma: sus traducciones irían a la base
  de datos, como los originales.
- **El chat** no se traduce: es texto de los jugadores.
