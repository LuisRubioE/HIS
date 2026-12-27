# TM: la tercera auditoría (27 de diciembre de 2026)

Una revisión externa encontró 167 defectos distintos (4 altos, 34 medios, 129 bajos) y 18 casos dudosos. Aquí consta, por causas,
qué hace CASTLE ahora y las lecturas tomadas. Las siglas son las del informe. Pruebas:
`backend/tests/test_tm_audit3_a.py` a `test_tm_audit3_g.py`. Las decisiones del responsable sobre los casos dudosos están en la
sección 82 de `CASTLE_FASE2_DISENO.md` y prevalecen sobre lo que aquí se diga.

## A. Preguntas abiertas y esperas

### Las preguntas abiertas: una sola lista

- `games/tm/open_questions.py` enumera lo que está por contestar (qué, quién y por qué no se puede hacer otra cosa). La usan las rutas que cambian el tablero, la mano, el fin del impulso, los pasos del Invierno, el fin del turno, la barra, las notificaciones y la página (`tm_question` en la partida).
- Orden de respuesta: carta en pausa por *Witchcraft*, sucesión, evento, batalla o movimiento en curso, retirada de un asedio roto, retirada de un puerto, bajas por peste. Una pregunta solo espera a las que van antes, así que la primera siempre se puede contestar. Las dos retiradas no esperan a una batalla en otro lugar. Las bajas de una pila que aún se reúne para un movimiento naval van antes que ese movimiento.
- Mientras tanto se puede: contestar, jugar en una batalla las cartas de cualquier momento, desmontar (5.3) y usar las herramientas del moderador. El moderador también contesta o cierra lo abierto antes de terminar un impulso o el turno.
- **FIXEV-1**: con el formulario de un evento abierto no se hace nada más. Si las unidades que nombra han cambiado, el formulario se rehace con las que hay.
- **FIXLAND-1**: con bajas por peste pendientes no se abre ninguna secuencia. En una partida guardada con las dos, primero se resuelve la secuencia y después las bajas.
- **FIXLAND-2**: la retirada de un asedio roto se elige antes de seguir. Los destinos se comprueban de nuevo al contestar. Con un solo destino legal se hace sola; sin ninguno, la pila se elimina; si ya se fue, no se pregunta.
- **FIXLAND-6**, **FLOW-A4**: el impulso no termina con bajas por peste ni con la retirada de un puerto por elegir.
- **FIXLAND-11**, **FLOW-A2**: al desmontar, la pregunta abierta cambia esa caballería por los regulares. En Primavera, si un despliegue ya no es posible, se aplican las bajas y el resto se queda.
- **FIXSEA-2**: el Invierno espera a la batalla naval del estallido de una guerra (9.4).
- **FIXSEA-4**: el paso de Argel no se cierra con bajas por elegir. Las que quedaron de un turno anterior se anulan.
- **FIXSEA-3**, **RUL78-1**: el turno, también el 7, no termina con la pregunta de la nao dañada abierta, y ninguno de los dos recursos se usa antes de contestar. Si en una partida guardada ya se usó uno, ese es el entregado y el otro se descarta.
- **FIXCP-1**: en la Fase de Acción, Francia firma Barcelona o Senlis en su propio impulso o cuando le toca y no hay otro abierto.
- **FLOW-A1**: una carta que no se puede jugar se rechaza con su motivo antes de preguntar por *Witchcraft*. Si la retenida deja de ser posible, vuelve a la mano, el diario dice por qué y la mesa sigue.
- **FLOW-A3**: la pausa de *Witchcraft* detiene también el mapa y el menú de acciones.
- **FLOW-1**: solo el moderador corrige los CP que dio un evento.
- **FLOW-2**: la cartografía espera como las demás acciones.
- **FLOW-A8**: el canje de *Holy War* tras una batalla campal se hace cuando se pregunta, no durante la retirada.
- **ORAACT-A1**: la ampliación a Canarias no entra en un espacio con peste o unidades enemigas ni sale de un asedio, y el líder que deja un espacio con peste tira su dado (13.1).
- **CARDS-A1**: el asalto y la guerra extranjera necesitan un impulso con CP.
- **PAGEA-11**, **PAGEA-13**: la página nombra la pregunta abierta y desactiva «Pass», el fin del impulso (también el del titular) y las acciones, con el motivo.
- **CONC-1**, **CONC-2**, **CONC-3**: una lectura que va a crear algo toma el bloqueo y vuelve a leer antes de escribir.

### Lecturas tomadas

- 11.1: una acción «is then executed to completion before any remaining CP are spent». Se aplica a todo lo que la acción deja por elegir.
- Las bajas por peste de un turno anterior no tienen efecto: el impulso de ese movimiento ya terminó.

### Preguntas para el responsable (contestadas: diseño, sección 82)

- Ninguna nueva.

## B. Enemigos, tratados, rendición y Primavera

### Quién es enemigo de quién (una sola regla)

- `engagement.enemy(gv, p, q, espacio)` dice si una potencia es enemiga de otra en ese espacio: la guerra declarada, más Castilla y los nazaríes en Gibraltar (20.1), el Papado y los musulmanes (21.7) y, tras la rendición, los moriscos y España (9.4). La usan el reclutamiento, el control, las líneas de comunicación, los asedios, las batallas, la intercepción, el movimiento y la Primavera.
- `engagement.held_by` da el dueño de un espacio a esos efectos: el marcador nazarí, tras la rendición, es de los moriscos.
- **ORAACT-1**: en una fortaleza sitiada no se construye nada, tampoco en Gibraltar durante la tregua ni en Roma si el aliado del Papado no está en guerra con el sitiador.
- **ORAACT-2**: para reclutar solo cuentan los enemigos de la potencia que recluta, no los de otra potencia del mismo jugador.
- **FIXPOW-1**: tras la rendición nazarí, aragoneses y norteafricanos entran en Gibraltar.
- **FIXPOW-3**: una clave nazarí en manos nazaríes (o moriscas) es siempre origen de una línea de comunicación. Un espacio nazarí que no es clave, con marcador, no lo es.
- **FIXPOW-4**: los moriscos toman el control de un espacio aunque España y el Norte de África no estén en guerra.
- **FIXPOW-8**: con España aliada del Norte de África, las fortalezas de los moriscos se pueden sitiar y asaltar. Su estrecho tampoco es el de un aliado.
- **ORAMOVE-5**: en la tregua, castellanos y nazaríes no entran en los espacios propios del otro, los controle quien los controle, salvo Gibraltar y los que tengan el marcador del propio jugador.
- **ORAMOVE-7**: un líder nazarí sin tropas no entra en Gibraltar si hay castellanos; lo mismo al revés.
- **ORAMOVE-8**: en Roma, Rávena y Ancona la intercepción sigue el frente papal, aunque las potencias mayores no estén en guerra.

### Tratados, guerras nuevas y rendición

- **ORAMOVE-1**: lo que terminó con la firma de Alcaçovas no vuelve si la paz se rompe: Portugal y los beltranejos ya no son aliados y no se reponen las reglas anteriores (`diplomacy.alcacovas_signed`). Lo que depende de la paz en vigor (Canarias, asentamientos) sí se levanta.
- **FIXPOW-2**: una guerra nueva separa solo a las dos potencias que entran en ella. Los asedios del mismo jugador contra otra potencia siguen.
- **FIXPOW-6**: con la Paz de Alcaçovas en vigor, un acuerdo no puede ceder a Portugal un espacio canario.
- **FIXPOW-7**: la paz de Barcelona, o la de un acuerdo, termina los asedios entre las dos potencias; los sitiadores se desplazan, como en Alcaçovas, y el diario lo anota.
- **FIXPOW-9**: tras la rendición, el menú naval ofrece una sola flota musulmana.
- **FIXPOW-10**: París cuenta como clave propia francesa para la milicia de un acuerdo y para la llegada de los líderes. Es una de las elecciones, así que un rey nuevo puede empezar en París.
- **FIXPOW-11**: los disturbios por *Boabdil* cautivo se ofrecen, tras la rendición, en los espacios propios norteafricanos.

### Despliegue de Primavera

- **ORASPR-1, ORASPR-7**: una zona marítima está cerrada por la guerra en el mar, no solo por la declarada, y la abre una escuadra de la potencia que despliega, no la de otra potencia del jugador.
- **ORASPR-2**: hasta la rendición de Cataluña, ningún líder francés salvo Anjou atraviesa los espacios catalanes, tampoco con *The Rise of France*.
- **ORASPR-3**: en cada despliegue va al menos una unidad o un líder de la potencia que lo hace. La excepción es un líder que mande a las dos.
- **ORASPR-4**: el líder de la potencia compañera puede ir en un despliegue mixto. Aparece sin marcar en el formulario.
- **ORASPR-5**: el levantamiento morisco detiene el despliegue como los disturbios.
- **ORASPR-A1**: la escuadra papal cierra una zona marítima a *The Rise of France* si el Papado está en guerra con Francia.
- Un líder que no puede ir se rechaza con el motivo; antes se quitaba sin decirlo.

### En el mar e Invierno

- **ORAMOVE-4**: con *Borgia*, la escuadra papal es una flota aparte: tiene su propio movimiento naval, no lleva tropas norteafricanas, y ni ella ni los barcos musulmanes entran en los puertos del otro.
- **ORASPR-A2**: una escuadra prestada no cruza un estrecho cerrado a las dos potencias, ni sale de Sevilla (o entra) sin paso por Jerez.
- **ORAVP-3, FIXSEA-A1**: la milicia de reemplazo de una potencia sin claves propias va también a claves ajenas que controla y a fortalezas construidas, cuatro unidades como mucho. La de Aragón o Castilla va además a lo controlado por España que no es espacio propio de ninguna de las dos coronas.

### Lecturas tomadas

- Las flotas de la Primavera se cuentan por potencia: Castilla y Aragón son una; los nazaríes exiliados y los otomanos, norteafricanos; los beltranejos, aparte de Portugal.
- Un líder solo puede entrar en Gibraltar si está vacío.
- El paso de Jerez o de un estrecho en un préstamo vale si lo tiene quien presta o quien recibe.
- El Tratado de Barcelona por la tercera vía no cambia el estado de guerra, así que no toca los asedios.

### Preguntas para el responsable (contestadas: diseño, sección 82)

1. **FIXPOW-5** (sin cambiar): la p. 44 parece permitir que *Boabdil* mande juntos a exiliados y moriscos; la sección 76 dice «nunca en formación con ellas». ¿Es *Boabdil* una excepción?
2. Los enemigos limitados de 9.4 (sin guerra oficial), ¿impiden reclutar en el espacio que ocupan? Hoy no (ORAACT-1, ORAMOVE-13).
3. Si una intervención enfrenta a dos potencias que ya tienen un asedio entre ellas, ¿siguen los sitiadores? Hoy se desplazan.
4. En la paz de Barcelona o de un acuerdo, ¿los sitiadores se desplazan (12.5), como en Alcaçovas, o se retiran (15.3)? Hoy se desplazan.
5. Cuando *Fernando* despliega con una sola corona, ¿basta con las unidades de la otra? Hoy sí, porque manda a las dos.
6. ¿El levantamiento morisco detiene también al Norte de África en la Primavera? Hoy sí; solo quedan fuera nazaríes y moriscos.
7. En la Primavera, ¿la escuadra de Portugal sirve a los beltranejos, y la norteafricana a los nazaríes, o son dos flotas? Hoy son dos.
8. Zahara, de doble origen, ¿es origen de línea de comunicación? 2.4 y el ejemplo de la p. 44 no coinciden. Hoy no lo es para los nazaríes.

## C. Guerra en tierra y probabilidades

### Cambio de fichas (5.3, 17.1)

- **ORAACT-3, PAGEA-A1, FIXEV-3, ORAWIN-5**: el cambio se busca de forma exacta en todo el tablero (`spring.make_change`, la misma cuenta en la página). Si existe una combinación de fichas que muestre el resultado, se encuentra. Las clases y las dos caras de una misma ficha se rehacen en un solo paso, también en las bajas, el despliegue de una guerra exterior y el regreso de Invierno. Las unidades que se pierden de más en Invierno constan en el diario.
- **PAGEA-4**: el panel de bajas avisa, antes de confirmar, si el reparto elegido cuesta más unidades y cuáles.

### Quién combate y quién está sitiado

- **FIXLAND-3**: quien entra en una fortaleza que estaba vacía al empezar el asedio también está sitiado.
- **FIXLAND-5**: las milicias de Milicias mercenarias combaten aunque sean de otra potencia del jugador sin unidades en la batalla. Las que se añaden dentro de una fortaleza sitiada se quedan dentro.
- **FIXLAND-12**: un bando solo otomano recibe como norteafricanas las milicias que cambian de bando.
- **ORAMOVE-6**: una fortaleza enemiga vacía, ya sitiada por otro enemigo suyo, cuenta con su controlador dentro para saber quién puede entrar.
- **ORAMOVE-9**: un líder neutral solo no cierra el paso.

### Evitar batalla, interceptar y retirarse

- **FIXLAND-4**: una pila de varias potencias solo evita la batalla hacia donde pueden entrar todas las que van. El panel dice qué destino está cerrado a cuál, y se rechaza antes de tirar. También se comprueban antes de tirar las fichas de quien evita o intercepta.
- **FIXLAND-7**: un líder solo en un espacio sin fortificar es capturado si interceptan allí unidades enemigas.
- **FIXLAND-13**: tras una retirada adentro solo se ofrecen los destinos que pagan los CP que quedan, con el coste real del impulso.
- **ORAWAR-3**: la retirada se juzga por las potencias que aún tienen piezas allí.

### Bajas de batalla (14)

- **ORAWAR-5**: las bajas se reparten por potencias, no por jugadores, y una baja impar no cae dos veces en la misma.
- **ORAWAR-6**: la mitad en regulares o caballería es de las bajas del bando, no de cada jugador.
- **NOV-A1, NOV-1**: Ataque por sorpresa sin impactos no elimina caballería, y las probabilidades cuentan ese caso.

### Asalto (15.1)

- **RUL78-A1**: un mismo jugador puede jugar las dos cartas de la ventana. Vuelve a preguntarse solo a quien tiene otra carta que sirve.
- **FIXLAND-9**: la Alhambra de Granada se puede jugar tras un Ataque por sorpresa del defensor; no tras uno del atacante.
- **FIXLAND-10**: un asalto por espacio e impulso, sea cual sea el aliado que lo haga.

### Regreso de Invierno (18.5, 18.7)

- **ORAMOVE-10**: las unidades de Canarias y de la excepción 6 pueden quedarse o ir al espacio fortificado más cercano.
- **ORAMOVE-11**: las escuadras de una menor en un puerto de su aliado pueden ir al puerto propio más cercano; si no se dice nada, se quedan.

### Probabilidades

- **NOV-2**: al salir de la peste cuentan las unidades y los líderes que pueden morir (13.1), con la elección mejor para quien mueve; los dados son un promedio.
- **NOV-3**: un movimiento naval de varias pilas cuenta juntos los barcos que ya van al mismo sitio. El panel da las cifras mientras espera a las demás pilas.
- **NOV-4**: contra una guarnición sin jugador de cuatro unidades o menos no se anuncia batalla ni porcentaje, sino un asedio, o que no lo habrá si no se la supera en número (21.1).
- **NOV-5**: junto a la cifra se avisa de que, si queda algún independiente en campo abierto, el atacante debe retirarse aunque gane (21.8). El porcentaje no cambia.
- **NOV-6**: el asalto cuenta las unidades que se pierden de más por falta de fichas (5.3).
- **NOV-7**: las probabilidades no dependen de que haya fichas para apartar a los sitiados; ya no fallan los destinos.

### Lecturas tomadas

- ORAWAR-6: quien elige primero solo está obligado a dar los regulares o la caballería que los que faltan por elegir no podrían dar.
- NOV-6: solo se aplica al asalto. En la batalla campal, las bajas esperadas siguen contando una unidad por impacto; no afecta a quién gana.
- FIXLAND-13: si después se añaden CP con un recurso, los destinos vuelven a ofrecerse.

### Preguntas para el responsable (contestadas: diseño, sección 82)

- NOV-5: ¿el porcentaje debe ser el de ganar la batalla (como ahora) o el de tomar el espacio?

## D. Mar, océano e Invierno

### Piratería, escoltas y exploración

- **ORAWAR-1**: solo dan dados de defensa el objetivo y quienes estén en guerra con la potencia activa, que es una (`piracy._active`). Ya no cuentan las guerras del Papado, de los moriscos ni de los beltranejos si sus barcos no son los que piratean.
- **ORAWAR-2**: antes del Turno 4, Orán, Béjaïa y los demás espacios bereberes no son objetivo de piratería ni dan dado por fortaleza.
- **ORAWAR-4**: la escuadra de una menor aliada que escolta en el océano da su dado y puede ser recompensa, como una propia. Vale también para los Wako (TM-119).
- **FIXSEA-8, ORAWAR-A1**: el líder naval pirata se queda si queda con él alguna escuadra de su jugador, también la de una menor aliada.
- **ORAMOVE-2**: ningún barco evita batalla, se retira ni entra en un puerto que aún no está en juego (`naval.adjacent`).
- **ORAACT-4**: en el Turno 2, Portugal va a las zonas 1 y 2 sin aviso; a la 3, con aviso.
- **PAGEA-16**: con una escuadra propia y otra prestada o capturada en el mismo sitio, la escolta (acción y Primavera) se ofrece dos veces y el jugador dice cuál va.

### Unidades de una potencia menor aliada

- Regla única: `_TmBoard.unit_player(m)` dice de quién es una unidad (prestada, capturada, corsario de Yerba o de una menor aliada), y `_TmBoard.squadrons_at(sitio, jugador)` cuenta sus escuadras.
- **FIXSEA-1**: la Peste, el +2 de escolta y el +1 de Ragusa leen a quien sirve la unidad, no la potencia impresa.
- **ORAVP-1**: la escuadra de una menor aliada da el +2 de escolta y el +1 de Ragusa.
- **ORAMOVE-3**: las unidades de una menor invernan en las claves, fortalezas y espacios estratégicos de su potencia mayor con los mismos límites que las de esta; las claves de la menor son una opción más.
- **ORAWIN-3**: el sitio para la milicia de una potencia rendida (18.6) cuenta las unidades de la menor aliada.

### Invierno

- **ORAWIN-1**: Aragón y *Ferdinand* no van a Canarias en el Invierno, en un desplazamiento (12.5), en una retirada ni en la Primavera (`engagement.castile_only`). Construir allí unidades aragonesas con *TM-101* sigue permitido (decisión de la sección 78).
- **ORAWIN-4**: una unidad catalana inverna sola solo en espacios estratégicos natales de Cataluña o Aragón.
- **ORAWIN-A1**: la rendición nazarí termina el préstamo de *Kemal Reis*; en la siguiente Fase de Robo va a un puerto natal norteafricano.
- **ORAWIN-6**: con las dos fichas moriscas en espacios distintos, *City State Rebels* y *Morisco Uprising* preguntan cuál se traslada.
- **ORAVP-2**: la línea de la Mesta atraviesa espacios de un aliado; el puerto final sigue siendo español.
- **SIM-1**: *Cardinal Cisneros Regent* forzada en Invierno abre la guerra igual que jugada: marcador, combate naval y separación.
- **FIXCP-6**: si una potencia sin sitio al decidir el Invierno lo tiene después, el plan se retira, se dice por qué y se pregunta de nuevo.
- **PAGEB-A1**: la lista de recursos en mano al empezar el Invierno (`tm_resources.pre`) solo la lee el moderador.
- **PAGEB-2**: 18.7 propone un asentamiento distinto a cada Nao y, si no hay más, la casilla de Naos construidas. El rechazo de un paso del Invierno se lee junto al botón pulsado.
- **PAGEA-7**: una pregunta abierta figura en el paso en que nace (18.1, 18.5, 18.7 o 18.8), no siempre en el primero.

### Moderador

- **FLOW-A6**: resolver a mano la rendición nazarí, o vaciar la cola de eventos con ella dentro, la cierra: no vuelve el turno siguiente.
- **FLOW-A7**: «Check the game set-up» no reparte otra vez el recurso inicial si el diario dice que se repartió.

### Lecturas tomadas

- Piratería: la potencia activa es la que piratea. En el Turno 1, Francia y Cataluña siguen siendo una sola armada. Si en la zona no hay barcos de la potencia ni de su menor, cuentan las guerras de los que haya.
- Una menor aliada de España inverna en espacios de las dos coronas; una aliada de Francia usa Barcelona solo con la excepción francesa, y no las demás claves catalanas.
- Quien elige qué regular morisco se traslada con *TM-069* es quien juega la carta; con *TM-125*, el musulmán.
- *Kemal Reis* vuelve al empezar el turno siguiente a la rendición, no en el acto.

### Preguntas para el responsable (contestadas: diseño, sección 82)

- *TM-069*: ¿elige el regular morisco que se traslada quien juega la carta o el jugador musulmán? La regla (20.1) no lo dice.
- *TM-101*: ¿deben poder construirse unidades aragonesas en Canarias? 21.8 solo prohíbe moverlas allí.

## E. Cartas de evento

- **PAGEB-1**: con TM-038 solo Francia (y el moderador) recibe las tres cartas que enseña España. El campo va marcado como secreto y la mesa lo recibe sin opciones; una partida guardada con el formulario antiguo queda igual de protegida. Misma protección en las respuestas de las rutas de eventos, que devolvían el evento siguiente de la cola sin filtrar. Buscando la misma fuga aparecieron otras dos, también cerradas: los números de los recursos ocultos de una Nao que pasa de su capacidad (`tm_engagement.pending.ids`, ahora solo para su jugador) y el estado anterior que guarda `tm_undo`, que podía llevar ajustes privados.
- **PAGEB-7**: Francia elige las cartas por su nombre, y el texto dice que su contenido está debajo de la mano.
- **RUL78-A2**: los 8 CP de TM-012 pagan solo acciones navales aunque un recurso amplíe el impulso; únicamente los CP del recurso son libres. Menú y mapa usan la misma comprobación (`impulses.only_refusal`).
- **FIXEV-2**: TM-049 nombra la escuadra por lo que es y dónde está, no por su posición en la lista de fichas. Si ya no está a su alcance, CASTLE vuelve a preguntar; si no queda ninguna, lo anota y cierra.
- **FIXEV-4**: el formulario de TM-123 es igual para la mesa haya o no un Evento obligatorio; el motivo lo lee solo quien contesta.
- **FIXEV-5**: con el límite de una guerra extranjera ya rebasado, solo se rechaza lo que se envía a esa carta.
- **FIXEV-6**: TM-049 solo captura escuadras que están en una zona marítima.
- **FIXEV-7**: en TM-019 una escuadra sola cuenta como unidad en Canarias.
- **FIXEV-8**: en TM-101 un espacio en disturbios no da derecho a los 6 CP. Si España la juega y nadie puede recibirlos, se avisa antes de gastar la carta. Con peste o enemigos en todos sus espacios, se anota y no sale un formulario vacío.
- **FIXEV-9**: TM-121 y TM-126 se rechazan como evento antes de jugarlas si no quedan fichas de asentamiento.
- **FIXEV-10**: TM-034 ya no rebasa la reserva: si ninguna pila creció, se retiran las últimas unidades colocadas de esa clase.
- **FIXEV-11 y RUL78-4**: TM-002, TM-067, TM-073 y TM-124 ofrecen solo las menores donde la influencia puede subir (ni vetadas ni en el nivel 6; `minors.can_rise`). TM-073 sin ninguna opción posible se rechaza antes de jugarla.
- **FIXEV-12**: TM-001, TM-002, TM-004, TM-005 y TM-071 ofrecen solo las opciones con objetivo o condición cumplida. TM-001, TM-005 y TM-071 se rechazan como evento cuando no se puede hacer nada. TM-004 sin espacios por los que tirar da sus 4 CP.
- **RUL78-2**: en TM-123, si la juega España o Portugal, su propia carta se sortea antes de que entre la del otro.
- **RUL78-3**: el descarte secreto de cartas natales queda en TM solo para el moderador.
- **RUL78-5**: un espacio en disturbios no da modificador ni derecho a tirar en TM-021, ni puerto a la Mesta, ni el segundo nivel de TM-109, ni los dos movimientos de influencia por Roma.
- **RUL78-7**: los eventos no añaden unidades nazaríes en un espacio no clave que perdió la condición natal (marcador de control nazarí, 20.1). Las claves no la pierden nunca.
- **RUL78-8**: en TM-096, en un espacio natal beltranejo o catalán, Portugal y Francia dicen de qué potencia es cada unidad terrestre, hasta que esa facción se rinda.
- **TEXT-1**: la segunda opción de TM-002 ya no dice «a mano».

### Lecturas tomadas

- RUL78-8: el dictamen de las dos potencias alcanza a Portugal con los beltranejos y a Francia con los catalanes, solo en los espacios natales de la segunda y solo para unidades terrestres.
- RUL78-5: en TM-109 y en los dos movimientos por Roma, «controlar Roma» no cuenta si Roma está en disturbios.
- FIXEV-11: una menor ya resuelta en el turno se sigue ofreciendo, según la lectura ya documentada.
- FIXEV-12: en TM-071, la primera opción sin formación que elegir ya no se ofrece para cobrar solo sus 2 CP.
- FIXEV-10: si no hay hueco, faltan las unidades que coloca el evento, no las que ya estaban en el mapa.

### Preguntas para el responsable (contestadas: diseño, sección 82)

- RUL78-8: ¿pensabas también en Portugal con los beltranejos y en Francia con los catalanes?
- Con TM-012 ampliada por un recurso, ¿la piratería pagada con los CP del recurso debe colocar marcador? Hoy ninguna piratería de ese impulso lo coloca.

## F. Cartas de respuesta, CP y deshacer

### Deshacer

- Regla única: `undo_steps.live_lines(db, partida, tipos, turno)` lee del diario lo jugado o tirado sin las líneas que deshizo el moderador; todas las lecturas de TM que deciden una regla pasan por ella.
- **UNDO-1**: un evento obligatorio devuelto a la mano por el deshacer vuelve a contar como no jugado: puede (y debe) jugarse. Si se deshace el deshacer, cuenta otra vez.
- **UNDO-2**: tras deshacer el cambio de turno, las bodas ya tiradas y deshechas se tiran de nuevo.
- **UNDO-3**: una carta recuperada o deshecha no cuenta como jugada ese turno (6.2); *Tanto Monta* puede ofrecerla.
- **UNDO-4**: una victoria revertida en el último turno se calcula de nuevo al avanzar, con los PV corregidos (22.4). El aviso de la página lo dice.
- **UNDO-6**: el menú ofrece recuperar la carta solo cuando el servidor lo acepta (`undo_steps.alone_since`), también después de un deshacer del moderador.
- **FIXCP-9**: si un pase decidido por adelantado no puede hacerse, solo su dueño ve el aviso y el motivo; el diario no lo cuenta a los demás, tampoco en partidas empezadas.

### Cuándo se juegan las cartas de respuesta y de combate

- **CARDS-1**: un asalto inmediato con *Master of Siege Artillery* o *Sabotaged Port Entrance* (TM-052, TM-055) se admite en la Fase de Acción o, en los Titulares, en respuesta a los CP de un evento (6.1). Fuera de ahí el servidor lo rechaza y la página no lo ofrece. El moderador puede siempre.
- **CARDS-3**: una carta de respuesta o de combate jugada por sus CP como la carta que dan *Tanto Monta* o *Italian Renaissance* da sus CP: es la carta de ese impulso.
- **CARDS-4**: *Ruler Falls Ill* cancelada por *Witchcraft* deja a su jugador 2 CP y sin ampliación.
- **CARDS-5**: *Nobles Return Home*, *Mercenary Militias* y *Boarding and Capture* se juegan también durante el impulso propio, como interrupción que no gasta el impulso ni sus CP; no mientras los demás tienen abierto el momento posterior a una acción.
- **CARDS-6, CARDS-9**: con un combate sin resolver no se juega desde la mano ninguna carta, ni como evento ni por sus CP; *Mercenary Militias* y *Nobles Return Home* van en su ventana, antes de los dados. Tampoco empieza un impulso con una carta de respuesta por sus CP mientras otro tiene abierto el momento anterior. La mano lo dice en cada carta.
- **CARDS-7**: en la ventana anterior a una batalla o un asalto, quien juega una carta y tiene otra que encaja sigue siendo preguntado.
- **CARDS-8**: *Torrential Rains* se pregunta antes de mover una Nao, antes de cualquier tirada (16.1 paso 3), a quien pidió que se le pregunte. Si se juega, la Nao se queda y se gastan el CP del movimiento y 2 más; si no, viaja. Si el moderador cierra la ventana, la Nao se queda y no se gasta nada.
- **CARDS-10**: *Witchcraft* solo cancela en la Fase de Acción, también en las ventanas de combate.
- **CARDS-11**: el ataque de *Maximiliano* se repite en cada impulso de su jugador, sea cual sea la carta, también si *Witchcraft* la canceló.
- **CARDS-12**: quien juega su última carta en una ventana pasa (11.0). Excepción: si los demás ya han pasado y el combate no ha terminado, no pasa solo, porque el Invierno empezaría en mitad del combate.
- **CARDS-A2**: en la Guerra Otomano-Veneciana, *Admiralty* se pregunta después de las dos tiradas; sus impactos y sus dados cuentan para la ronda y para el desempate de «más dados». Si el moderador cierra la ventana, la ronda se resuelve con lo tirado.
- **CARDS-A3**: en una guerra exterior, *Nobles Return Home* ofrece las milicias que luchan en la carta, y *Mercenary Militias* añade milicias a la pila propia hasta el límite de la carta (en Bretaña, las castellanas no pasan de los bretones que queden).

### CP de la carta y del recurso

- **ORAACT-6**: los primeros CP gastados son los de la carta, hasta su valor, y los siguientes, los del recurso, se juegue cuando se juegue. El +1 por repetir una acción (11.0) se aplica solo a los CP del recurso, así que ya no depende de cuándo se jugó.
- **ORAACT-7**: un líder castellano sitiado no va a Canarias en vez de ampliar el impulso (16.3).

### Lecturas tomadas

- Una acción pagada en parte con CP de la carta y en parte con los del recurso cuenta como del recurso: cuesta 1 más si repite, y no encarece las siguientes.
- *Mercenary Militias* en una guerra exterior: la pila propia en la carta vale como «a stack of your units that are not under siege».
- Fundar un asentamiento y la tirada de Cartografía no son un movimiento de la Nao, así que no abren la ventana de *Torrential Rains*.

### Preguntas para el responsable (contestadas: diseño, sección 82)

- ORAACT-6: ¿puede jugarse el recurso con CP de la carta sin gastar? CASTLE sigue permitiéndolo.
- ORAACT-6: ¿se gastan siempre primero los CP de la carta, y la acción pagada con los dos cuenta como del recurso?
- CARDS-7: ¿puede un jugador jugar *Nobles Return Home* y *Mercenary Militias* en la misma ventana? Las reglas no lo limitan y ahora se admite.
- CARDS-A3: ¿vale una pila en la carta de guerra exterior para la primera opción de *Mercenary Militias*?

## G. La página

### La página se pone al día

- **PAGEA-1**: el cursor en una casilla de texto ya no detiene la página. Se espera 5 segundos desde la última tecla (20 con una lista abierta) y después se redibuja conservando el texto, el foco y el cursor. Un aviso que la página abrió sola (`#tm-win-pop`) tampoco la detiene. Lo elegido para mover se recorta a lo que sigue en el sitio. Mientras algo sí la detiene (un diálogo, una pieza en la mano) se ve «The game has changed…» con el botón «Show the changes», y «It is your move now.» si es el caso. Vale para los cinco juegos: el defecto estaba en el código común.

### A quién se le dice que la mesa espera

- **PAGEA-2, FIXCP-7**: `GET /tm/waiting` devuelve en `mine` la espera privada de quien pregunta, y solo a él: la carta antes de un impulso, la carta de respuesta y el paso. Su barra, el título, la señal de la pestaña y «Show me» lo tratan como su turno.
- **FIXCP-7**: durante la pausa por una posible *Witchcraft* la barra dice a todos «a possible response card (who is not shown)», y solo quien debe contestar recibe el aviso.
- **FIXCP-8**: con los 6 CP de la Regencia de Argel abiertos (18.1) solo se espera al musulmán. Una batalla o una retirada abiertas en Invierno van antes que los pasos del Invierno.
- **FLOW-A5**: con una retirada pendiente, la respuesta lleva en `also` a quien además puede seguir jugando; la barra, las notificaciones y los tiempos de espera nombran a todos.
- **FLOW-A9**: quien debe contestar a una petición de paso (2.4, 16.8) recibe una espera privada, «Passage», con aviso. No detiene a nadie.
- **PAGEA-6**: hechos todos los pasos del Invierno, la barra lo dice y ofrece «End the turn ↓».
- **PAGEA-14**: el aviso del final dice quién ganó y con qué victoria. El panel del Invierno ya no ofrece «End Turn» con el final pendiente.
- **PAGEB-4**: «Show me» abre la hoja aunque esté cerrada.

### Lo que se ofrece es lo que el servidor admite

- **PAGEA-5**: el despliegue de Primavera y el asalto empiezan con las unidades que admiten los líderes (5.1; `spring.within_limit`), con la milicia fuera antes que los regulares, y dicen el límite.
- **PAGEA-8**: «Response card: immediate assault» solo sale en un asedio donde la carta sirve: *TM-055* pide un puerto.
- **PAGEA-9**: «Declare war on the Papacy» no sale en el titular, en Invierno ni sin una carta en mano que no sea propia (Home).
- **PAGEA-10**: los destinos que no están en juego (2.4), los que el servidor niega y los que los CP de una carta propia no pueden pagar (11.0) no se iluminan y dan su motivo. En una zona oceánica «todos los barcos» son solo las naos (16.1). La piratería con una nao pide un asentamiento de otro jugador.
- **PAGEA-12**: el número elegido para interceptar desde un espacio no pasa a la pregunta del siguiente.
- **PAGEB-10**: si los CP de un impulso no pueden pagar el asalto, quedan solo los asaltos sin coste de una carta. Sin barcos en el mar ni nao con objetivo, la piratería sale en «Not possible now» con su motivo.

### Avisos y detalles

- **PAGEA-15**: al terminar un impulso, o el titular, se avisa de los movimientos navales gratis sin usar.
- **PAGEA-17, TEXT-2**: los textos mandan a la pestaña donde está hoy cada control. El motivo entero de cada destino negado se lee en «Where they may not go, and why». Los demás textos menores están corregidos.
- **PAGEB-3**: las barras de espera y de final y los relojes del moderador se leen en modo oscuro.
- **PAGEB-5**: los avisos salen por encima de los diálogos.
- **PAGEB-6**: con el teléfono apaisado el mapa mide al menos 36 rem y sus cuatro botones están en fila, a la vista.
- **PAGEB-8**: el desglose de los PV lleva la línea de los 2 de Otranto.
- **NOV-8**: al revertir la victoria de una partida cerrada, se avisa al moderador de que la repetición ya enseñó todas las manos.
- **NOV-9**: en TM el pase no pide la segunda confirmación por omisión (su diálogo ya pregunta cuál de los dos); quien eligió confirmar todo la ve en ambos. El piloto automático no la pide.
- **NOV-10**: el aviso del final y su botón se ven en pantalla completa.

### Lecturas tomadas

- En la formación que se propone (5.1) la milicia queda fuera antes que los regulares y la caballería va la última en salir; el jugador lo cambia.
- La petición de paso no detiene la partida: su espera avisa, pero no figura en la lista pública.
- Mientras hay una retirada pendiente, los demás pueden actuar, como hasta ahora: solo cambia a quién se avisa.

### Preguntas para el responsable (contestadas: diseño, sección 82)

- **NOV-8**: ¿debe prohibirse reabrir una partida cerrada después de que la repetición haya enseñado las manos? Hoy se puede, con el aviso.
- **FLOW-A10**: ¿debe avisarse a alguien de que falta terminar el turno cuando el Invierno está hecho? Hoy lo dice la barra, sin notificación.
