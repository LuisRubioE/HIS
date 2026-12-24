# Imperial Elegy: preguntas de reglas para la mesa (109)

Reunidas el 23 de diciembre de 2026 a partir de lo que ya aplica CASTLE (fases IE-1 a IE-8). Cada pregunta
dice la **lectura que el servidor aplica hoy**. Todas son blandas: avisan, no impiden, salvo que el moderador
ponga el grupo en «impide». Basta contestar con el número y «sí», «no» o la otra lectura. Las que tienen
interruptor cambian sin tocar código.

El detalle de cada una está en `CASTLE_IE_REGLAS_DISENO.md`: la fase entre paréntesis y el registro de la
sección 8.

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
6. **Naval Arms Race:** el descuento de 1 CP es solo para quien jugó la carta y nunca baja de 1 CP. La
   segunda potencia que elige paga entero y se corrige a mano.
7. La EF colonial de élite se reconstruye desde la reserva. CASTLE no sabe si ya estuvo en juego.
8. Las reservas otomanas se cuentan con la mano de obra turca, sin distinguir las árabes.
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

26. **Los NMP se suman tal cual.** Salir del puerto (1) y una travesía europea (1) suman 2. Por eso una flota
    en puerto solo llega a su caja y a los puertos de esa caja.
    **Un indicio en contra, visto al jugar partidas de prueba (24 de diciembre de 2026):** el Ejemplo 1 de 12.3
    lleva una flota de San Petersburgo al Báltico, al Atlántico Norte, al Mediterráneo Occidental y al Oriental
    con un solo NMP. Con la suma de hoy costaría 2: lo que hace CASTLE no encaja con el ejemplo impreso. ¿La
    salida del puerto va incluida en la travesía europea? Hasta que respondáis, CASTLE sigue como está.
27. Entrar en un puerto termina el movimiento. Si no, los dos puertos de Egipto harían de canal que esquiva
    una negativa de Suez.
28. A un espacio con rebeldes se entra solo si es propio o no tiene control.
29. El permiso de los Dardanelos dura el turno. La negativa de Suez dura hasta que se levante.
30. **IE-R11.** ¿Se puede pacificar donde otro jugador tiene influencia? Hoy avisa, y si la pacificación
    tiene éxito, la influencia del otro se queda.
31. Pacificar sin influencia propia, o con rebeldes presentes, avisa.

## F. Fase Final (IE-6; interruptores en `ie_rules["end"]`)

32. **IE-R30.** Una independencia con varias banderas: elige el moderador. La alternativa es la primera
    bandera impresa.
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
46. **El tope de 3 NG que puntúan:** hoy no se aplica solo, y puntúan todos los NG que haya en la mano.
    Tampoco se completa la mano hasta 3 al estallar la Gran Guerra.
47. *Extreme Militarism* resta 1 PV cuando no hay Gran Guerra. Si la mesa además pone un marcador de −1, se
    contaría dos veces.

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
    turno de la GW (antes de EE. UU. e Italia). ¿Correcto?
81. **Impulsos extra de la alianza con menos jugadores (25.7.1):** ¿cuántos y cuándo? Hoy los da el moderador
    a mano desde el panel («Give the GW impulse to…»).
82. **EE. UU. e Italia en la Gran Guerra:** sus impulsos los toma el primer jugador de su alianza (la misma
    lectura que IE-R2). ¿Correcto?
83. **IE-R40. Marcador de batalla de trinchera (28.1.1):** se coloca en «deadlock». ¿Cuándo pasa a ventaja del
    defensor o del atacante, y cuándo se quita? Hoy lo pone, gira y quita la mesa desde el panel.
84. **IE-R41.** El Imperio otomano se rinde con Estambul y Ankara ocupadas (30.1), también tras The Second
    Rome. ¿Correcto?
85. **25.2.2, alianza sin jugadores:** el procedimiento lo hace la mesa. ¿Hace falta automatizarlo?
86. **Guerras coloniales (29.2):** la tabla y sus modificadores no están en los datos de CASTLE. Hoy se tiran
    a mano y el moderador anota los CP de bonificación en el panel. ¿Alguien tiene la tabla?
87. **Bloqueo (29.1):** ¿qué deja bloqueada a una potencia? Hoy solo se avisa. EE. UU. pierde 1 de estabilidad
    si hay barcos enemigos en el Atlántico Norte (29.1.1), y eso sí lo hace el servidor.
<!-- agent A -->
88. **El tablero libre con el grupo «influence» encendido (5.7):** un jugador que pone, quita o gira a mano
    un marcador de influencia, diplomacia, alianza, control o MPIT recibe un aviso en «avisa» y un rechazo
    en «impide» (el moderador, nunca). Se exceptúa a la potencia que resuelve a mano un evento (su carta
    jugada como evento, o un evento obligatorio pendiente). ¿Basta esa excepción, o hay otros casos en los
    que el jugador deba mover esos marcadores a mano?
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
    revelación al lanzar la guerra la hace el jugador desde su panel de NG. ¿Correcto?
<!-- agent B -->
98. **K-3 en batalla (5.6.2):** el −1 se cuenta una vez por bando cuando algún ejército de la fuerza principal
    no tiene LdC, y solo se mira la LdC de las potencias jugadoras (la de una menor no se traza, igual que en la
    pérdida de pasos de K-3). ¿Correcto? ¿Y un CE sin ejército en su espacio?
99. **Ejército Profesional (33.2):** el ejemplo de 19.10 suma el +1 del 1.er Ejército británico junto con el −1
    del asalto anfibio. ¿Vale en toda batalla terrestre antes de la Gran Guerra, también en la defensa? Hoy lo
    teclea la mesa.
100. **La pérdida extra del atacante en una trinchera (28.1):** hoy se suma en toda batalla terrestre contra un
    espacio con trincheras salvo en la batalla de trinchera dentro de un espacio (28.1.2), que teclea la mesa.
    ¿Se suma también allí?
101. **El estado amenazado (23.2):** si la tabla de los Estados balcánicos da el mismo estado como amenazado y
    como amenazante, hoy queda a mano. ¿Se vuelve a tirar? Y el «1 = a elección» de esa tabla: ¿elige quien
    jugó la carta?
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
    contándola a ella, y que entonces el evento no ocurre. Hoy CASTLE no deja: la trata como cualquier evento
    obligatorio, y el moderador tendría que hacerlo a mano. ¿Cuenta la Home Card entre esas tres cartas?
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
    dentro de su propia casilla con trincheras?
117. **Solo queda el fuerte (28.1.4):** si en una batalla de trincheras no queda más que el fuerte, ¿se considera
    eliminada la fuerza principal de la defensa?
118. **Las minas y las cartas de combate (19.0):** ¿se resuelven las minas antes o después de declarar las cartas?
119. **Unidades desplazadas al acabar una guerra:** cuando hay varias casillas legales, ¿quién elige a cuál van?
120. **Guerra de liberación:** ¿pueden los rebeldes amigos apoyar la batalla del liberador?

## Resueltas por el camino

- **IE-222 Peace in Our Time (Francia):** 3 PV, misma imagen que las de Alemania y el Reino Unido. Lo
  confirmó una foto de la carta impresa el 22 de diciembre.
- **IE-082 Wilhelm II:** el texto impreso coincide palabra por palabra con el catálogo.
