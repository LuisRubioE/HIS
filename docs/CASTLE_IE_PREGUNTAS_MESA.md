# Imperial Elegy: preguntas de reglas para la mesa (147)

Reunidas el 23 de diciembre de 2026 a partir de lo que ya aplica CASTLE (fases IE-1 a IE-8). Cada pregunta
dice la **lectura que el servidor aplica hoy**. Todas son blandas: avisan, no impiden, salvo que el moderador
ponga el grupo en «impide». Basta contestar con el número y «sí», «no» o la otra lectura. Las que tienen
interruptor cambian sin tocar código.

El detalle de cada una está en `CASTLE_IE_REGLAS_DISENO.md`: la fase entre paréntesis y el registro de la
sección 8.

**Desde el 31 de diciembre de 2026 CASTLE aplica el reglamento 1.1 (marzo de 2026) en todas las partidas**, también en las ya
empezadas: `CASTLE_IE_REGLAS_DISENO.md`, «Reglamento 1.1».

## A. Secuencia, CP y cartas

1. **IE-R19.** Tras una guerra, el siguiente impulso es del jugador que sigue al que declaró, y la guerra
   rompe la serie de pases consecutivos. ¿Correcto?
2. **IE-R8.** El tope de 4 CP del CP Chain, ¿incluye la carta jugada? ¿Una serie de movimientos navales es
   «una acción»?
3. **IE-R20.** La carta guardada es **extra**: no cuenta en el reparto siguiente. Interruptor:
   `saved_card`, que puede ser «extra» o «counts».

## B. Construir (IE-2a)

4. ¿El Reclutamiento tiene tope por acción? Hoy cada ejército, paso o CE es una acción con su línea.
5. La EF se **construye** donde se podría **mover**. 12.10 solo describe el destino del movimiento.
6. **Naval Arms Race:** el descuento de 1 CP es para quien jugó la carta y para la segunda potencia que elige, y nunca baja
   de 1 CP.
7. La EF colonial de élite se reconstruye desde la reserva. CASTLE no sabe si ya estuvo en juego.
8. Las reservas otomanas se cuentan con la mano de obra turca, sin distinguir las árabes. Desde el 28 de diciembre, con
   `hand` en `ie_auto`: cada clase con su mano de obra, y las dos juntas con la industria (pregunta 190).
9. Las llaves de la unificación alemana cuentan como propias de Alemania cuando las controla.
10. **IE-R12.** Los fuertes se construyen solo en espacios que el jugador **controla**.

## C. Influencia y diplomacia (IE-2b)

11. «África» de 12.5.2 y de la Conferencia de Berlín es el submapa de África.
12. «La unidad de otro jugador» de 12.6 es cualquier unidad (ejército, CE, EF o naval) de un jugador
    distinto del que actúa.
13. La Guerra Civil Americana sigue en curso mientras haya un marcador de control de la CSA en el mapa.
14. **Incorporate:**
    - pone marcadores de control austriacos en todos los espacios del menor y saca su marcador de aliado;
    - no toca las fichas del menor;
    - Hungarian Obstinacy no lo impide.
15. Quitar la alianza **propia** con 12.9 avisa, porque la regla habla de la de otro jugador.
16. **MPIT:** una acción pone un marcador; el tope físico es 20.
17. **IE-R13.** Supremacía naval:
    - cuenta el puerto del propio menor, que debe tocar una caja donde el jugador activo tenga más unidades
      navales que el aliado del menor;
    - cuentan solo las unidades en la caja, del jugador y de su aliado, no las de sus menores.
18. Poner diplomacia en un menor aliado de otro jugador avisa, porque en 12.8 cada menor tiene un solo
    jugador.

## D. LoC, control y desplazamiento (IE-3; interruptores en `loc.READINGS`)

19. **IE-R10.** La influencia llega por LoC completa, cajas navales incluidas. Apagado, solo por tierra.
20. **IE-R28.**
    - Las llaves de origen coloniales (India, Canadá...) son fuentes de suministro.
    - Un jugador con una sola llave de origen no tiene fuente, porque la regla dice «a al menos otra».
21. **IE-R29.** El «puerto amigo más cercano» en paz es uno propio, o uno no controlado con influencia propia.
    El de una menor aliada no cuenta.
22. El espacio de la propia unidad no cuenta en la cadena de LoC. Así, un ejército que pacifica no tiene la
    LoC rota.
23. **La LoC y los pasos marítimos:**
    - no cruza los Dardanelos sin controlarlos, porque el permiso de 3.4.1 es para mover;
    - Suez se cierra en guerra si un enemigo tiene Egipto;
    - Dinamarca no la cierra.
24. El «más cercano» de 5.7 se cuenta en conexiones por todo el mapa, sea de quien sea lo que hay en medio.
25. Las menores aliadas de un beligerante entran en su guerra. Una menor que solo tiene marcador de
    diplomacia queda neutral.

## E. Movimiento en paz y pacificación (IE-4)

26. **Resuelta (reglamento 1.1, marzo de 2026; 12.3).** Salir de un puerto a una casilla europea ya es la travesía europea: un
    solo NMP para cualquier distancia por aguas europeas, como en el ejemplo impreso. Hasta el 30 de diciembre de 2026
    CASTLE cobraba 2.
27. **Resuelta en parte (12.3).** Las casillas no europeas cuestan 1 NMP cada una. Entrar en un puerto termina el movimiento: si
    no, los dos puertos de Egipto harían de canal que esquiva una negativa de Suez.
28. A un espacio con rebeldes se entra solo si es propio o no tiene control.
29. El permiso de los Dardanelos dura el turno. La negativa de Suez dura hasta que se levante.
30. **IE-R11.** ¿Se puede pacificar donde otro jugador tiene influencia? Hoy avisa, y si la pacificación
    tiene éxito, la influencia del otro se queda. Desde el 28 de diciembre, con `hand` en `ie_auto`, la influencia del
    otro se retira: el espacio pasa a ser de quien lo pacifica.
31. Pacificar sin influencia propia, o con rebeldes presentes, avisa.

## F. Fase Final (IE-6; interruptores en `ie_rules["end"]`)

32. **IE-R30.** Una independencia con varias banderas: elige el moderador. La alternativa es la primera
    bandera impresa. Desde el 28 de diciembre, con `hand` en `ie_auto`, elige el jugador que pierde el espacio
    (pregunta 188).
33. **IE-R33.** El redespliegue italiano con más de dos espacios se decide con un dado, como dice 22.4
    literalmente. La alternativa es que elija el moderador.
34. Japón entra en la caja de construcción solo cuando ya está en juego, es decir, con una ficha suya en el
    tablero.
35. Un ejército de una menor que no está en la caja sale de las fichas sin usar.
36. Francia pasa a la Tercera República con estabilidad 1 **o menos**.
37. Los zuavos vuelven si Argelia es francesa, aunque tenga marcador de pacificación.
38. **IE-R48.** La mano de obra por encima del tope se recorta a 5 y el exceso se pierde.

## G. Puntos de victoria (IE-8; interruptores en `victory.READINGS`)

39. Un objetivo de clasificación con 0 no puntúa. Leído al pie de la letra, seis potencias empatadas a 0
    serían todas primeras. Stability sí puntúa siempre.
40. **IE-240 Finish off the Turks:** la frase del recuadro gris es una alternativa («una u otra»), como en
    IE-229 e IE-230.
41. **IE-238:**
    - «keys in Asia» se cuenta por continente; la carta impresa dice «on the Asia map»;
    - las «llaves coloniales» de Rusia son las llaves del mapa de Asia que no son espacios propios.
42. **IE-249 Death Grip:** las llaves propias «perdidas» son las que el Otomano no controla ahora. No se guarda
    la historia.
43. La penalización de estabilidad y los PV especiales también cuentan en el estallido de la Gran Guerra.
44. El bono de la Gran Guerra, tomado del resumen del catálogo:
    - es 4 menos el turno de la GW, para los miembros no eliminados de la alianza ganadora frente a los
      neutrales;
    - tras el turno 5 gana el neutral con más PV.
45. El catálogo y las cartas impresas del módulo difieren en IE-205, IE-213, IE-221 e IE-238. Manda el
    catálogo, que parece la versión posterior.
46. **El tope de 3 NG que puntúan:** resuelta el 28 de diciembre con el texto de 20.11 y 25.5. Quien tendría un cuarto
    NG devuelve uno al robar, y al estallar la Gran Guerra cada potencia completa su mano hasta 3 (roba tres y guarda
    uno, en secreto) antes de revelar y puntuar. Las partidas sin los eventos automáticos siguen como antes.
47. *Extreme Militarism* resta 1 PV cuando no hay Gran Guerra. Desde el 28 de diciembre, si la mesa además pone un
    marcador de −1, se cuenta una sola vez. ¿Correcto?

## H. Guerra (IE-5) y Gran Guerra (IE-7)

48. **IE-R2.** Italia en guerra la juega el beligerante principal de su bando (15.4.1), no el primero en
    iniciativa (22.4).
49. **IE-R3.** Las reparaciones de 16.2.3 las paga solo el atacante, como dice el texto.
50. **IE-R6.** La cesión territorial tras tomar la capital da **todos** los objetivos, ocupados o no.
51. **IE-R17.** Con un atacante neutral, el defensor que está en una casilla se desplaza hacia
    «comprometido», en lectura literal.
52. **IE-R24 e IE-R25.**
    - Pasar solo se permite con presupuesto de 2 o menos, aunque no quede ninguna acción legal. ¿Correcto?
    - Marchar a través de un espacio enemigo vacío no lo ocupa.
    - Las unidades de un espacio marchan juntas.
53. **Desplazamientos de alianza en una guerra:**
    - abandonar a una menor aliada (G-11) desplaza una casilla en sentido contrario al atacante;
    - solo se desplaza el defensor principal;
    - ¿se desplazan también los que se unen a la guerra?
54. El defensor puede combatir sin carta.
55. Los dos objetivos de una guerra de unificación italiana deben ser adyacentes. La tirada de unificación
    (22.1.5) se hace a mano.
56. **IE-R36.** Francia como beligerante principal que pierde una guerra pasa a la Tercera República.
57. **IE-R23.** ¿Cómo es la iniciativa con tres o más potencias en guerra?
58. La paz negociada no tiene ganador, así que no da opciones de tratado, salvo que el resultado diga otra
    cosa. Ahora sus términos (quién toma opciones, cuántas y el resto en palabras) los ofrece un beligerante
    principal y los acepta el otro: ver la 72.
59. Las reservas vuelven a casa en la desmovilización. Ahora las que se desplegaron en la guerra vuelven
    solas; las que ya estaban en el mapa antes de la guerra no se tocan.
60. **JNO (operaciones navales conjuntas):** solo se cuentan el marcador y su CP. La operación misma la
    resuelve la mesa.
61. «El defensor puede rechazar» una rendición: no está claro qué se rechaza. Hoy se acepta la rendición
    tal como se hace.
62. Las conexiones transmapa y las del Transiberiano son lentas para marchar. El ferrocarril usa el
    Transiberiano, pero no las transmapa.
63. Se entra a un espacio sin control con influencia propia o rebelión propia. Si no, es neutral.
64. **J-9:** los barcos desplazados de un puerto van a la primera caja de ese puerto.
65. **I-13:** «las unidades que avanzaron» son las del atacante que quedan en el espacio tras la batalla.
66. **IE-R46.** Ejércitos indios con la India inestable:
    - 18.2.1 aplica el modificador de estabilidad británico, que es lo que hace hoy el código;
    - 33.2.2 dice −1 fijo, y es mi lectura, por ser la regla específica.
67. **IE-R49.** Dinamarca, tercera opción de alianza: el reglamento dice «–» y la ayuda de juego dice
    «Alemania».
68. **IE-R7.** Bloqueo de la Gran Guerra (29.1): ¿el −1 es al máximo de la pista o a la industria actual?
    Hoy, al máximo (nunca por debajo de 3); la industria solo baja si queda por encima.
69. **IE-R38.** ¿Existe la acción extra de la Gran Guerra?
70. **K-3, LdC rota en guerra (5.6.2):**
    - «al empezar cada impulso del dueño» lo leemos como el inicio del impulso de guerra de la potencia en la
      maniobra; una potencia sin presupuesto no tiene impulso y no pierde nada;
    - solo cuentan las pilas propias, no las de sus menores aliadas (una menor no tiene impulso). ¿Correcto?
    - el paso lo toma el ejército más fuerte (como en una batalla); ¿lo elige el jugador?
71. **Marcadores de presupuesto de guerra (14.3):** van a la casilla de ese número del tablero del
    jugador, en la primera pista que lo tenga (industria, estabilidad, mano de obra, claves). Con
    presupuesto 0 salen del mapa. ¿Hay una pista concreta?
72. **Paz negociada (15.5, 16.1, «binding»):** la registramos como el bando que toma opciones de tratado
    (o ninguno), cuántas (0 a 2, como una victoria mayor) y el resto en palabras, que la mesa hace cumplir.
    - ¿Puede dar más de 2 opciones, u opciones a los dos bandos?
    - ¿Cuenta como derrota de Francia para la Tercera República (33.3)? Hoy no.
73. **Batalla naval en la maniobra:** solo la aceptamos donde se detuvo un movimiento naval de guerra
    (15.2.1), en una caja con unidades opuestas al empezar la maniobra (15.1) o donde atacan los barcos
    desplazados (19.11). ¿Puede haber otra, por ejemplo contra barcos enemigos en un puerto sin moverse?
74. **H-19 (15.2), solo acciones de guerra:** durante la maniobra ocultamos los movimientos de paz de los
    beligerantes. Falta lo mismo para reclutar y reacondicionar (el grupo «Build» del panel). ¿Se
    prohíbe también construir fuertes o FE durante la guerra?
75. **Crisis (23.0), International Conference (IE-067):** su +2 cuenta solo en la primera tirada de la
    crisis (las de dos pasos, como Powder Keg o The Black Hand, no lo suman en la segunda). ¿Correcto?
76. **Crisis, «una vez por partida»:** un segundo resultado de International Conference se vuelve a tirar.
    ¿Correcto?
77. **Crisis, el culpable:** solo se registra cuando la tabla nombra a una potencia. «Minority Nationality»,
    «Bordering Nation», «Espionage» y los demás los decide la mesa. ¿Quién es el culpable en cada uno?
78. **Bandos de la Gran Guerra (25.2):** CASTLE pone en guerra a los jugadores según la pista de alianzas
    (alineados y comprometidos por igual) y, como ya hacía `relations.py`, también a las menores aliadas de
    cada uno. 25.2.1 dice que las menores entran solo por los resultados ** de la crisis o por Minor Power
    Entry. ¿Las menores aliadas quedan fuera hasta entonces?
79. **Voluntad Nacional (25.6):** los aumentos van a las pistas de estabilidad, mano de obra e industria de
    la hoja de la potencia, cada aumento a una pista distinta. ¿Son esas las pistas?
80. **Un neutral que se une en el invierno (29.3):** toma el último lugar de los jugadores en el orden del
    turno de la GW (antes de EE. UU. e Italia). ¿Correcto? Hoy, con la Gran Guerra automática, ocupa el impulso extra de su
    alianza o, si no lo tiene, el primer lugar que no es de un jugador.
81. **Impulsos extra de la alianza con menos jugadores (25.7.1):** ¿cuántos y cuándo? Hoy, uno por cada
    jugador de menos, en el lugar que ocuparía ese jugador; lo toma cualquiera de la alianza.
82. **EE. UU. e Italia en la Gran Guerra:** sus impulsos los toma el primer jugador de su alianza (la misma
    lectura que IE-R2). ¿Correcto?
83. **IE-R40. Marcador de batalla de trinchera (28.1.1):** se coloca en «deadlock». ¿Cuándo pasa a ventaja del
    defensor o del atacante, y cuándo se quita? Hoy lo lleva CASTLE según 28.1.1: ventaja del primero que gana,
    «deadlock» cuando gana quien no la tenía, y se quita cuando un bando sale o es expulsado.
84. **IE-R41.** El Imperio otomano se rinde con Estambul y Ankara ocupadas (30.1), también tras The Second
    Rome. ¿Correcto?
85. **25.2.2, alianza sin jugadores:** resuelto: lo hace CASTLE (ver también la 162).
86. **Guerras coloniales (29.2):** resuelto: no hay más tabla que el texto de la regla, y CASTLE la
    aplica (dudas de lectura, de la 157 a la 160).
87. **Bloqueo (29.1):** ¿qué deja bloqueada a una potencia? Hoy, no tener línea de comunicación de la capital a una
    caja naval que no sea el Báltico ni el mar Negro. EE. UU. pierde 1 de estabilidad si hay barcos enemigos en el
    Atlántico Norte (29.1.1).
<!-- agent A -->
88. **El tablero libre con el grupo «influence» encendido (5.7):** un jugador que pone, quita o gira a mano
    un marcador de influencia, diplomacia, alianza, control o MPIT recibe un aviso en «avisa» y un rechazo
    en «impide» (el moderador, nunca). Se exceptúa a la potencia que resuelve a mano un evento (su carta
    jugada como evento, o un evento obligatorio pendiente). ¿Basta esa excepción, o hay otros casos en los
    que el jugador deba mover esos marcadores a mano? **Resuelta por el dueño (30 de diciembre de 2026):** con todo
    automático, solo el moderador cambia el tablero a mano; quien resuelve un evento lo hace con sus preguntas.
89. **H-19 (15.2) al construir:** durante la maniobra de su guerra, un beligerante no recluta ni
    reacondiciona (se rechaza en «impide» del grupo «war»). Fuertes, FE y barcos nuevos solo avisan, aunque
    el grupo esté en «impide» (sigue abierta la 74). ¿Los barcos nuevos cuentan como «reclutar»?
90. **La Tercera República (33.3), «alliance track actions»:** leemos que son las acciones del MPIT (12.7):
    los 2 CP gratis van +2 a un marcador o +1 a dos, de cualquier potencia, antes de que empiece la
    Resolución de Alianzas, una vez por turno. Tras usarlos, el marcador de gobierno pasa a su cara «usada»
    y vuelve a valer el turno siguiente. Si nadie pulsa la resolución y el turno avanza solo, se pierden.
    ¿Correcto?
91. **Italia (22.2), CP gratis del MPIT:** el texto no está en los datos de CASTLE. ¿Quién los gasta, cuántos
    y cuándo? Hoy se hacen a mano.
92. **La tirada de unificación de Italia (22.1.5):** ¿cuántos dados, qué número hace falta y qué pasa con
    cada resultado (L-6)? Hoy se tira a mano.
93. **La India tras su independencia (33.2.2):** «nadie puede controlar la India» lo aplicamos solo al
    espacio «India» (influencia, diplomacia y pacificación avisan); Bengala y los demás espacios indios no.
    El Reino Unido conserva un ejército indio como máximo (avisa al construir otro). ¿Correcto?
94. **Eastern Ambitions (IE-238):** Rusia paga 3 CP del impulso, revela la carta y pone su control en
    Manchuria o Corea; los demás marcadores de influencia y control de ese espacio salen, las unidades se
    quedan. ¿Correcto? ¿Se puede usar fuera del propio impulso?
95. **La Ciudad de la Luz (R-3):** −1 punto cuando un enemigo ocupa París en guerra, una vez por ocupación
    (si París se libera y se vuelve a ocupar, otra vez). ¿O una vez por guerra?
96. **Continental Focus (R-1):** el tope naval de Alemania (2 escuadras, 2 acorazados) y la pacificación a
    2 CP valen hasta que Alemania se unifica (todas las casillas de la unificación alemana con su control).
    ¿Y si un evento (Naval Arms Race u otro) cambia ese tope?
97. **Napoleon's Legacy (IE-224):** la pérdida de estabilidad por declarar una guerra de conquista baja en 2
    solo si la carta ya está revelada al declarar, y nunca se convierte en ganancia (como mucho, 0). La
    revelación al lanzar la guerra la hace el jugador desde su panel de NG o, desde el 28 de diciembre, con una
    casilla de la propia declaración. ¿Correcto?
<!-- agent B -->
98. **K-3 en batalla (5.6.2):** el −1 se cuenta una vez por bando cuando algún ejército de la fuerza principal
    no tiene LdC, y solo se mira la LdC de las potencias jugadoras (la de una menor no se traza, igual que en la
    pérdida de pasos de K-3). ¿Correcto? ¿Y un CE sin ejército en su espacio?
99. **Ejército Profesional (33.2):** el ejemplo de 19.10 suma el +1 del 1.er Ejército británico junto con el −1
    del asalto anfibio. ¿Vale en toda batalla terrestre antes de la Gran Guerra, también en la defensa? Hoy lo
    teclea la mesa.
100. **La pérdida extra del atacante en una trinchera (28.1):** hoy se suma en toda batalla terrestre contra un
    espacio con trincheras, también en la batalla dentro de un espacio (28.1.2). ¿Es así?
101. **El estado amenazado (23.2):** si la tabla de los Estados balcánicos da el mismo estado como amenazado y
    como amenazante, hoy se vuelve a tirar. ¿Es así? Y el «1 = a elección» de esa tabla: ¿elige quien
    jugó la carta? Hoy, sí.
102. **La reserva de bonificación (25.6):** hoy es un ejército de reserva a plena fuerza tomado de la reserva de
    fichas; la del Reino Unido, un ejército británico a plena fuerza que espera en su caja de eventos. ¿A plena
    fuerza o reducido? ¿Y si no queda ninguna ficha?
103. **27.4, «después de que todas las potencias beligerantes hayan jugado»:** hoy se lee como el final del
    Paso de Maniobra (27.7). ¿O es después de cada ronda de impulsos?
104. **Carta de combate de la GW (26.1):** jugada en una batalla, hoy va boca abajo frente a la potencia principal
    del otro bando si es jugadora; si no, la nombra quien la jugó. ¿Frente a quién va si el otro bando tiene
    varias potencias?
105. **Asalto anfibio y 19.11:** tras ganar, los barcos del defensor en el puerto se desplazan a la caja de la que
    vino el asalto (como en el ejemplo de 19.10); tras otra batalla, a la primera caja del puerto. ¿Quién elige la
    caja cuando el puerto da a varias?
106. **El ejemplo de Verdún (28.1):** el texto que tenemos se corta en «Germany eliminates their reduced army in
    Belgium and…». La prueba llega hasta las pérdidas (Alemania 2, Francia 3). ¿Alguien tiene el final del
    ejemplo?

<!-- agent C -->
107. **La puerta de «Listo» de la Diplomacia (11.1):** como en TM, los anuncios empiezan cuando todos los
    jugadores menos uno dicen «Listo». Una potencia sin jugador no cuenta (con cinco jugadores bastan cuatro).
    Los anuncios siguen el orden del panel de Diplomacia (Alemania, Reino Unido, Francia, Austria, Rusia,
    Otomanos). ¿Es ese el orden de turno de 11.1, o cambia con el orden de impulsos de 4.3?
108. **Diez minutos de Diplomacia (nota de 11.2, B-8):** el moderador ve el tiempo de negociación del turno junto a
    sus relojes, y nada se corta. ¿Quiere la mesa un aviso al llegar a los diez minutos, o basta con verlo?
109. **Pérdidas navales, 19.6:** la mayoría de las pérdidas en acorazados «mientras puedan» choca con «un barco no
    jugador solo se elimina cuando los barcos jugadores están reducidos». Ejemplo: un acorazado menor reducido junto
    a escuadras jugadoras completas y una pérdida que tomar. Ningún reparto cumple las dos. Hoy el jugador que reparte
    a mano se ve rechazado, y el plan del servidor (un lado sin jugador, o sin respuesta) deja de exigir la mayoría y
    toma la pérdida (P3). ¿Cuál de las dos reglas manda?

<!-- agent enforce -->
110. **Las lecturas en «exige» (23 de diciembre de 2026):** desde ahora las partidas nuevas rechazan al jugador
    las reglas inequívocas. Las que descansan en una decisión IE-R sin firmar solo avisan: IE-R2, IE-R8, IE-R10,
    IE-R11, IE-R12, IE-R23, IE-R24, IE-R28, IE-R29, IE-R40 e IE-R41. Lo mismo pasa con las de las preguntas 5, 8,
    11 a 13, 15, 18, 26, 27, 29 a 31, 52, 54, 55, 57, 62, 63, 65, 73, 74, 83, 84, 88, 89, 93, 96, 103 y 104. ¿Cuáles
    firma la mesa tal como están, para que pasen a rechazarse? La lista completa, por grupo, está en el documento de
    diseño, sección «De asistido a exige».
111. **Impulsive Ruler (IE-105) por sus CP:** la carta dice que puede jugarse por CP con tres cartas o menos en la mano,
    contándola a ella, y que entonces el evento no ocurre. Desde el 28 de diciembre CASTLE lo permite, y la carta natal
    cuenta entre esas tres («3 cards in your hand»); los NG, no. Su evento ya no puede jugarse por gusto, solo cuando
    sube la Tensión Mundial (9.1.5). ¿Correcto?
112. **Tanzimat Reforms (IE-011) y sus propios CP:** 12.13.1 y la carta dejan al Imperio otomano industrializar con lo
    que Tanzimat permite. ¿Pueden ir a Industrialización los 3 CP de la propia carta, o solo la carta que regala otra
    potencia? Hoy se aceptan los dos.
113. **Liberal Reforms (IE-016) y los ejércitos de reserva:** «los CP de esta carta no pueden usarse para construir
    ejércitos nuevos». CASTLE lo aplica al reclutamiento; para levantar un ejército de reserva solo avisa. ¿Es la
    reserva un ejército nuevo?

<!-- partidas enteras jugadas el 24 de diciembre -->
114. **La alianza y el neutral empatan (2.2.2, 2.3):** la alianza gana la Gran Guerra y su mejor jugador empata a PV con
    el mejor neutral. ¿Comparte la victoria toda la alianza con el neutral, o solo el miembro empatado? Hoy, toda.
115. **Una flota que gana tras ser interceptada (19.1, 19.8):** ¿puede seguir su movimiento por aguas europeas, o solo
    entrar en un puerto amigo adyacente? Hoy lo segundo, y solo avisa.
116. **La pérdida extra del atacante en trincheras (28.1):** ¿se aplica también cuando quien ataca es el Defensor,
    dentro de su propia casilla con trincheras? Hoy, sí.
117. **Solo queda el fuerte (28.1.4):** si en una batalla de trincheras no queda más que el fuerte, ¿se considera
    eliminada la fuerza principal de la defensa?
118. **Las minas y las cartas de combate (19.0):** ¿se resuelven las minas antes o después de declarar las cartas?
119. **Unidades desplazadas al acabar una guerra:** cuando hay varias casillas legales, ¿quién elige a cuál van?
120. **Guerra de liberación:** ¿pueden los rebeldes amigos apoyar la batalla del liberador?

<!-- los eventos y las cartas de respuesta, 27 de diciembre -->
Las siguientes salen de programar los eventos. Todas tienen ya una lectura en CASTLE: lo que se pregunta es si es la buena.

121. **Impulsive Ruler (IE-105) y la Crisis (23.0):** la Tensión Mundial llega a 5 y alguien tiene la carta, que es
    respuesta obligatoria. ¿Se juega antes o después de tirar la Crisis? Hoy se tira primero la
    Crisis; si no estalla la Gran Guerra, después se juega Impulsive Ruler.
122. **Chinese Intervention (IE-026):** la carta trata al ejército Qing como rebelde «para retirarse». ¿Lo es también para
    lo demás (pacificación, enviar EF, quién lo combate)? Hoy, sí.
123. **Rebellions in China (IE-036):** la carta la juegan el Reino Unido, Francia, Rusia o Alemania. El «otro jugador» que
    elige quien la juega, ¿puede ser cualquiera, también Austria-Hungría o el Imperio otomano? Hoy, sí.
124. **Empire of the Sun (IE-096), «si Japón no está controlado por otro jugador»:** ¿el marcador de aliado de otro cuenta
    como control? Hoy, sí: con Japón aliado de otro, la carta no se puede jugar.
125. **Boer Wars (IE-086) y Graveyard of Empires (IE-031):** ¿la ficha especial va además del marcador de pacificación, o en
    su lugar? Hoy los bóeres llevan los dos, y Afganistán, el marcador solo si hay allí un ejército o una EF.
126. **Modernization (IE-011):** la carta que otro jugador ofrece, ¿puede ser un evento obligatorio o una carta natal?
    **Resuelta (12.13.1):** un evento obligatorio, sí, y lo lleva a cabo el otomano; una carta natal, no.
127. **Divide and Conquer (IE-025):** el marcador de pacificación elegido está donde el jugador activo no tiene ejército ni EF.
    ¿Quién tira para pacificar? Hoy se suman los 2 y no hay tirada.
128. **Otto von Bismarck (IE-001):** la potencia menor atacada que no tiene aliado, ¿puede buscar ayuda (Seeking Aid)?
    Hoy no: ningún otro jugador entra en esa guerra.
129. **Aux Armes, Citoyens! (IE-006):** ¿los neutrales se unen o declinan sin coste alguno? Hoy, sí.
130. **Indian Ocean Arms Trade (IE-065), segunda opción:** «roba una carta adicional», ¿es una carta en total? Hoy, una.
131. **Balance of Power (IE-004) con un defensor que no es jugador:** hoy contesta su aliado; si no lo tiene, acepta. Y
    el defensor sigue luchando con su propio presupuesto. ¿Es así?
132. **IE-041, IE-054 e IE-098:** ¿las juega cualquiera que las tenga, también el jugador activo? Hoy, sí.
133. **Cartas de combate (18.1):** ¿solo las juegan los dos jugadores que declaran en esa batalla? Hoy, sí. La
    excepción son IE-305 e IE-306, que juega cualquiera que las tenga.
134. **They Shall Not Pass (IE-306) fuera de una casilla con trincheras:** hoy la batalla pasa a ser de trincheras, con
    la ventaja para quien la ganó. ¿Es así?
135. **Siege Guns (IE-058) y Flank Attack (IE-059):** ¿Siege Guns es solo del atacante, contra el fuerte de la casilla que
    ataca? Si Flank Attack elimina el último paso, ¿la victoria decisiva llega sin tirar los dados? Hoy, sí a las dos.
136. **Resuelta (27.2):** el evento de una carta de la Gran Guerra ocurre después de la acción del impulso. CASTLE lo guarda hasta
    entonces. Son inmediatos el de Exhaustion (27.3) y el de un neutral (27.4).
137. **Submarines:** ¿puede apuntar a un aliado en guerra? ¿«Bloqueada el turno pasado» es el último invierno? Hoy, sí a
    las dos.
138. **Political Pressure:** «ejército junto al enemigo», ¿se mira al jugarla o al final del turno? Hoy: al elegir, para
    saber a quién obliga; al final, para saber si cumplió.
139. **Exhaustion:** ¿puede dejar a un jugador en PV negativos? Hoy no baja de 0.
140. **IE-301 y los aliados de antes de la guerra que siguen fuera (25.2.1):** ¿solo entran en el bando de su aliado?
    Hoy, sí, salvo en los Balcanes.
141. **Las unidades navales de Estados Unidos:** la regla 32.1 dice «las 4» y solo hay una ficha de acorazado. ¿Qué lleva?
    Hoy, las que permiten las fichas.
142. **Una potencia que acaba de entrar:** no mueve ni ataca hasta que acabe el próximo impulso del jugador activo. ¿Y si
    ese jugador es neutral y no tiene más impulsos en el turno? Hoy, sigue parada hasta que lo tenga.
143. **La carta de la Gran Guerra de un neutral (27.4):** ¿se pregunta en orden de turno, antes del invierno? Hoy, sí.
144. **Una guerra que lleva la Tensión Mundial a 5 (13.3, 23.0):** la Tabla de Crisis no imprime fila para una guerra. ¿En
    cuál se tira? Solo puede pasar si el moderador declara la guerra, porque con la Tensión en 3 o más un jugador no puede
    (12.17.1). Hoy la guerra espera, el jugador activo elige la fila, y si estalla la Gran Guerra, la guerra termina ahí.
<!-- 145 a 194: releídas contra el reglamento el 30 de diciembre de 2026 -->
Las preguntas 145 a 194 se releyeron una por una contra el reglamento el 30 de diciembre. No queda ninguna para la mesa: las que
resolvió el reglamento están abajo, en «Resueltas con el reglamento», y las tres últimas las decidió el responsable, con su
número de siempre.

## Decididas por el responsable (31 de diciembre de 2026)

- **146, los marcadores de Yihad (33.6):** se descartan solo al acabar una guerra en la que estuvo el Imperio otomano, en un bando o
  como beligerante principal (`jihad.was_in`). Una guerra de otros no los toca.
- **188, la bandera de una menor nueva en un espacio con varias (4.7.1, IE-R30):** la elige el jugador que pierde el espacio, y si no
  lo pierde ninguno, un dado. Ya era así.
- **194, recuperar una clave que no costó estabilidad (33.5, 33.6, 30.0):** no da nada. Ya era así.
- **Las decisiones de la Guerra Colonial (29.2; cambia en parte la 156):** las bajas, los espacios y quién los toma los contesta el
  líder de cada alianza por ella: Alemania o el Reino Unido, y si no puede elegir, el siguiente en el orden 25.7. En el peor
  caso son 8 preguntas y no 24. Un aliado que quiera opinar pulsa en el panel de la Gran Guerra «Guerra Colonial: decidir junto con
  el líder» (`gw_say`), antes o con la pregunta abierta: entonces contestan los dos, y si no coinciden, un dado. Vale hasta que lo
  quite. El reparto de los CP de bonificación (29.2.1) sigue siendo por acuerdo de todos, como manda la regla. Una Guerra
  Colonial ya empezada antes de este cambio acaba como empezó.

## Resueltas con el reglamento (30 de diciembre de 2026)

**CASTLE no seguía la letra, y se corrigió:**

- **150, la alianza con la CSA (IE-032):** es permanente, así que tampoco la cambia el realineamiento de un tratado (16.2.2).
- **167, Rapid Deployment en la Gran Guerra (33.2, 15.1):** es una acción de movimiento naval entera. Puede entrar en una casilla naval
  con barcos enemigos, y se combate al empezar la Maniobra. A un puerto con barcos enemigos no se ofrece. En un puerto caben cuatro
  unidades navales (5.5.4), no tres. Además, los combates navales de apertura de 15.1 se libran ahora también en la Gran Guerra, al
  empezar la Maniobra de cada turno: 27.0 remite a las reglas de guerra.
- **168, las batallas de trincheras (4.2.1):** sus marcadores no tienen límite. Siempre puede empezar otra.
- **172, México y Canadá (32.1, 15.3):** un espacio ocupado sigue ocupado aunque la unidad se vaya. CASTLE lo recuerda hasta que el
  enemigo quede solo en él.
- **184, la operación naval conjunta (15.2.2):** los aliados «may remove their markers». El que no mueve nada conserva el suyo.
- **189, el paso de ejército del Militarismo (20.1):** es el primer paso de la Fase Final, así que cuenta la mano de obra y la industria
  de antes de 20.5 y 20.6. Tampoco puede superar las nuevas.

**La letra ya decía lo que CASTLE hace:** 145 (33.6 y 18.2.1 frente a 19.5: solo en tierra, un marcador), 147 y 148 (IE-081), 149 (IE-032),
151 (IE-094), 152 (2.2.4 y 2.3), 155 (IE-072), 156 (25.2.2, 25.7, 32.4), 157 a 159 (29.2, 4.9.4), 160 (29.2.1, 26.2, 26.3), 161 (27.5.2),
165 (32.4, 13.4), 166 en su segunda parte (31.0), 171 (28.2, 18.7), 173 (14.2, 14.2.1), 174 (8.2, 14.2), 176 (16.2.5: el ganador reparte cada
ganancia, una tras otra), 178 (17.0), 180 (16.1.1), 182 y 183 (15.1, 19.7, 33.2), 186 (15.5), 187 (15.6), 192 (33.5) y 193 (33.2, 5.7).

**La regla calla y se conserva la lectura de CASTLE**, salvo que la mesa diga otra cosa: 153 y 181 (tras un evento se eliminan las unidades
sin LdC adonde ir, porque el espacio controlado más cercano tampoco la tendría y se desplazarían sin fin; al acabar una guerra van a él),
154, 162, 163, 164, 166 en su primera parte, 169, 170, 175, 177, 179, 185, 190 y 191.

<details><summary>El enunciado de cada una</summary>

145. **Marcadores de Yihad (33.6):** «When OT fights a battle… may discard a Jihad marker to give their opponent a -1
    modifier». Hoy: solo en batallas terrestres, un marcador por batalla, y basta con que el Imperio otomano dirija el bando
    o tenga una unidad en su fuerza. ¿Vale en la batalla naval, o más de uno a la vez?
147. **Conquest of Central Asia (IE-081), el ejército de reserva perdido:** ¿puede volver a levantarse? Hoy, sí: en una clave
    natal rusa del submapa de Asia, fuera del límite de mano de obra, y nunca más de uno a la vez.
148. **IE-081 al desmovilizar:** «RU may leave one reserve army on the map». Hoy el servidor pregunta a Rusia, y solo puede
    dejarlo en el submapa de Asia, porque en otro sitio la misma carta lo elimina en tiempo de paz.
149. **American Civil War (IE-032):** «Both the UK and FR may place» una escuadra y un marcador de diplomacia. Hoy la escuadra
    llega con un movimiento naval normal, pagado, y va sola; y la diplomacia de una potencia no impide la de la otra.
150. **La alianza permanente con la CSA (IE-032):** hoy no la quitan ni la acción de 12.9 ni Secret Treaty (IE-064).
    ¿También resiste a las opciones de victoria de una guerra?
151. **The Boxer Rebellion (IE-094):** «all player units can enter spaces containing Boxer armies». Hoy entran también donde
    otra potencia tiene el control, sin guerra con ella, y al desaparecer los bóxers se desplazan.
152. **Victoria automática (2.2.4):** hoy se comprueba tras cada acción, no solo al final del turno. Si varias potencias la
    cumplen a la vez, ganan todas. ¿Correcto?
153. **Ejércitos sin LdC y sin ninguna casilla propia con LdC adonde ir (5.6.3, 5.7):** la regla no dice qué pasa. Hoy, tras
    un evento, se eliminan.
154. **Los PA que da un evento a quien ya no tiene impulso abierto (9.1.4, un evento descartado):** hoy se pierden.
155. **Japón (3.4.6, IE-072):** «Players may now place diplomacy and ally markers in Japan». Hoy la diplomacia en Japón se
    rechaza hasta que se juega Meiji Restoration.
156. **Las decisiones de una alianza (25.2.2, 25.7, 29.2, 30.1, 32.4):** «if there is a dispute», se tira un dado. Hoy cada jugador
    que tiene algo que decidir contesta a la vez y, si no coinciden, un dado elige entre lo propuesto. ¿Es así?
157. **Guerras coloniales (29.2), qué cuenta:** ¿«elite unit» es un cuerpo de élite o una EF colonial de élite (con su +1 como
    unidad y otro como élite)? ¿La supremacía naval pide barcos de una sola alianza en las dos cajas, sin neutrales? Hoy, sí a las dos.
158. **Un continente controlado (29.2.1):** la tirada enemiga cuenta como 0. ¿Cuentan sus modificadores? Hoy, sí. Y para «todos los
    espacios», los de potencias neutrales no cuentan; los de nadie o en rebelión, sí.
159. **Los espacios que toma el ganador (29.2):** ¿solo los vacíos que son del enemigo o de nadie? Hoy, sí: nunca los de una
    potencia neutral ni los que están en rebelión.
160. **Los CP de bonificación (29.2.1):** «come to an agreement». Hoy cada jugador que puede recibirlos propone un reparto por
    turno; si alguien de la alianza rechaza todos, se pierden. ¿Pueden ir a Italia o a Estados Unidos? Hoy, no.
161. **Reclutamiento en la Gran Guerra (27.5.2):** ¿los dos ejércitos salen de la misma pista de mano de obra (británica o
    colonial, turca o árabe)? ¿Como mucho una EF y un ejército de un aliado en cada acción? Hoy, sí a las dos.
162. **Ninguna alianza tiene jugadores (25.2.2):** el dado nombra dos potencias. ¿Cuál va a cada alianza? Hoy la primera va a la
    Triple Alianza, salvo que la segunda sea Alemania; si una no la juega nadie, se vuelve a tirar.
163. **Jugadores arrastrados por la crisis (23.5):** ¿quién estaba «implicado»? Hoy: en la Crisis bosnia, Austria-Hungría y
    la potencia culpada; en la marroquí y en la revuelta de Urabi, quienes tomaron partido en el evento.
164. **Vecinos (23.3):** «bordering nation», ¿es la que tiene un espacio unido por tierra a otro de la potencia? Hoy, sí, y Estados
    Unidos no cuenta nunca.
165. **Declarar la guerra a un neutral que no es jugador (32.4):** hoy es gratis, en el impulso propio, y no se puede atacar a
    una potencia estrictamente neutral ni a la que tiene aliada o con marcador diplomático alguien de la propia alianza.
166. **Rendición (30.1):** ¿los fuertes de la potencia rendida se retiran con sus unidades? ¿Se quedan sus marcadores de
    ocupación? Hoy, sí a las dos. Y si las dos alianzas quedan a la vez con una sola potencia y sin neutrales, hoy ninguna
    ha ganado y decide la estabilidad (31.0).
167. **Rapid Deployment (33.2) al entrar en la Gran Guerra:** ¿puede llevar a una batalla? Hoy, no: solo a donde no hay enemigos.
168. **Se acaban los ocho marcadores de batalla de trincheras (28.1.1):** hoy no empieza otra: el vencido se retira.
169. **Moverse a una batalla de trincheras (28.1.5):** hoy el tren entra en el espacio y se detiene allí.
170. **Mano de obra agotada (27.6), el −1:** ¿es de la potencia que dirige la batalla? Hoy, sí; en una flota defensora, la que tiene
    más unidades navales. El Reino Unido y el Imperio otomano se agotan cuando sus dos pistas están a 0.
171. **Quitar el fuerte para no retirarse (28.2):** «prior to GW turn 1», ¿es solo el turno 0 de la Gran Guerra o también las guerras
    de antes? Hoy, solo el turno 0.
172. **Estados Unidos (32.1):** no hay ficha de ocupación de Estados Unidos. Hoy México o Canadá cuentan como ocupados
    mientras una unidad terrestre de su bando esté sola allí, sin fuerte enemigo.
173. **Quién se desplaza al declarar una guerra (8.2, 14.2.1):** los que se unen no se mueven nunca; se mueve la segunda
    potencia, o el aliado de la menor atacada. ¿Es así? Con Balance of Power se mueve solo la potencia nombrada, no el
    aliado de una menor.
174. **Italia (8.2):** «el mismo desplazamiento» que quien la ayuda. Hoy, si nadie la ayuda, sola con su dado.
175. **Términos duros con los dos en la misma casilla de alianzas (8.3):** la regla solo dice qué hacer si ambos son neutrales
    (un dado). Hoy se hace lo mismo en cualquier otra casilla compartida.
176. **Ceder a un aliado (16.2.5):** el ganador puede dar **una** ganancia (un espacio o el marcador de +1 carta) a un aliado de su
    bando. ¿Una por guerra o tantas como quiera? Hoy, una.
177. **No quedan marcadores de diplomacia para una alianza (4.2):** hoy el jugador dice cuál de los suyos del tablero va allí.
178. **Movimientos gratis al final de la guerra (17.0):** «los ganadores primero». Entre varios, hoy: el beligerante principal
    y después el orden de turno; en una paz blanca, el bando atacante primero. El redespliegue va antes que el movimiento
    naval, cada unidad se mueve una vez en cada uno, y el naval lleva una unidad terrestre (12.3). ¿Es así?
179. **El tratado de un ganador que no es jugador (16.2):** hoy elige un jugador de su bando o, si no hay, un dado. Y no renuncia
    nunca a un bloqueo (17.1).
180. **Ocupar la capital de una potencia que no es jugador (16.1):** hoy es una victoria normal, no una mayor.
181. **Desplazamiento sin destino (5.7):** si ningún espacio propio tiene LoC, hoy van al espacio controlado más cercano; si no hay
    ninguno, se eliminan. ¿Es así?
182. **Batallas navales de apertura (15.1):** quien pierde la suya, aunque sea el atacante, se retira como un defensor (19.8).
183. **Rapid Deployment (33.2):** el movimiento naval gratis del Reino Unido se hace al empezar la Maniobra, antes del primer
    impulso de guerra, y las unidades terrestres acaban en un puerto amigo.
184. **Operación naval conjunta (15.2.2):** el catálogo solo dice que los aliados con marcador mueven juntos. Hoy entran todos
    los que tienen el marcador puesto cuando otro toma la acción, cada uno mueve sus barcos y las batallas se libran cuando
    todos han acabado.
185. **Barcos desplazados de un puerto con dos casillas navales (19.11):** hoy elige su dueño. Los de una potencia que nadie
    juega los lleva el servidor.
186. **Rendición del atacante (15.5):** el defensor puede rechazarla y la guerra sigue. ¿También la segunda vez? Hoy, sí.
187. **Italia fuera de una guerra (15.6):** hoy cuando un enemigo ocupa Roma, igual que un jugador con su capital.
189. **El paso de ejército del Militarismo (20.1):** «como un reclutamiento de 1 PA». Hoy se pregunta con las otras elecciones de la
    Fase Final, con la mano de obra de 20.5 ya puesta, y no puede superar los límites de 7.2 y 7.3.
190. **Reservas árabes (33.6, 7.3):** las turcas se cuentan con la mano de obra turca, las árabes con la árabe, y las dos juntas
    con la industria. ¿Es así?
191. **Estambul sin nadie que conceda el paso (3.4.1):** hoy el paso queda abierto. Si lo controla una menor, contesta su aliado.
192. **Ankara, capital otomana (33.5):** hoy lo es siempre que Rusia controla Istanbul, no solo tras ganarla en una guerra.
193. **Ejércitos indios al acabar la guerra (33.2):** vuelven después de los movimientos gratis. Si el Reino Unido no controla
    ni India ni Bengal, hoy se desplazan como cualquier otra unidad y, si no hay adónde, se eliminan.

</details>

## Resueltas por el camino

- **IE-222 Peace in Our Time (Francia):** 3 PV, misma imagen que las de Alemania y el Reino Unido. Lo
  confirmó una foto de la carta impresa el 22 de diciembre.
- **IE-082 Wilhelm II:** el texto impreso coincide palabra por palabra con el catálogo.
