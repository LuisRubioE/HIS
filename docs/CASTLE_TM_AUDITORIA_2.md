# TM: la segunda auditoría (26 de diciembre de 2026)

Una revisión externa encontró 219 defectos distintos (10 altos, 72 medios, 137 bajos) y 31 casos dudosos. Aquí consta, por causas,
qué hace CASTLE ahora, las lecturas tomadas y lo que queda por decidir. Las siglas son las del informe. Pruebas:
`backend/tests/test_tm_audit2_a.py` a `test_tm_audit2_g.py`. Resumen en la sección 76 de `CASTLE_FASE2_DISENO.md`.

## A. Mapa, otomanos, beltranejos y moriscos, disturbios

- **MAP-1:** Bayona y Fuenterrabía están unidas por un camino.
- **MAP-2 a MAP-6:** ya no hay camino entre Málaga y Granada, Ceuta y Badis, París y Bourges, La Coruña y León, ni Nápoles y Atella. Los seis casos se comprobaron en el tablero impreso.
- **MAP-7:** Añaza es un espacio simple. Si una partida tiene allí un asedio en curso, sigue contando como fortificada hasta que termine.
- **MAP-8:** París cuenta como clave natal francesa fortificada (repliegue, asedio, asalto y desplazados). Su control no pasa a nadie más: un asalto con éxito elimina a los de dentro sin cambiar el marcador (20.7).
- **MAP-9:** hay tres fichas otomanas con espadas cruzadas. Los supervivientes de la Guerra Otomano-Veneciana llevan las tres, y las once fichas sirven para hacer cambio.
- **MAP-10:** Túnez, Ragusa y Canarias son espacios de origen independiente al ceder espacios (2.1, 9.1 d).
- **MAP-11:** Ragusa y Zara están en la zona «Dalmatia» y Bastia en «Corsica». *Threat to Rome* y los PV de Borgia siguen contando Córcega (21.7).
- **RULE-1:** los otomanos comparten guerras, paces y alianzas de Norte de África (20.2), en tierra y en el mar. Sirven para la carta natal norteafricana, para el despliegue de Primavera, para el control y como objetivo de piratería.
- **RULE-A1:** un espacio ganado por otomanos recibe marcador norteafricano.
- **RULE-11, REGA-8:** antes de la rendición nazarí, los moriscos forman como nazaríes (con norteafricanos u otomanos solo bajo un líder de ambas potencias). Después, nunca con norteafricanos ni otomanos. Los otomanos forman como norteafricanos.
- **RULB-2:** Francia y los beltranejos son aliados mientras lo sean Francia y Portugal y no se haya firmado la Paz de Alcaçovas (9.2).
- **REGA-2, RULE-7:** la Primavera y los movimientos de evento «como en Primavera» aplican los límites de 9.4 y 20.1, también en los espacios de paso: beltranejos, catalanes, moriscos, y aragoneses y norteafricanos en Gibraltar durante la tregua. Un líder sin unidades sí puede entrar en Gibraltar. La página solo ofrece los destinos válidos para las unidades elegidas.
- **RULE-10:** los mismos límites rigen al interceptar, evitar batalla, retirarse y levantar un asedio.
- **PLAY-4:** las unidades catalanas pueden entrar en Perpiñán y Ceret (18.5, 22.1 y ejemplo de la p. 16).
- **REGA-7:** tras la rendición nazarí, quien está en guerra con Norte de África puede entrar, asediar y tomar los espacios con marcador nazarí de los moriscos (9.4).
- **RULC-4:** el control y la retirada de disturbios desde un espacio adyacente se juzgan por potencia: solo la bloquean las unidades en guerra con la potencia que actúa, y los guanches siempre (2.2, 12.2, 12.4).
- **RULE-5, REGA-4, EV5-5:** tras TM-107, los beltranejos actúan solo con los CP de un recurso que amplíe un impulso portugués, en un impulso por turno. Reclutan solo en Tui y Sanabria si las controlan, y asaltan con las reglas de la Paz de Alcaçovas. El marcador se guarda en `tm_resistance_active`.
- **EV2-10:** *Treaty of Tordesillas* rinde también a los beltranejos que volvieron con TM-107; Tui deja de ser clave.
- **RULE-6:** el apoyo a la causa beltraneja exige que Francia y Portugal sean aliadas.
- **TAB-1, REGC-5:** un espacio en disturbios no da tirada ni carta (reinos de Aragón, casas nobles, Perpiñán), y las claves propias en disturbios cuentan entre las dos que restan una carta. Un Levantamiento Morisco vale como disturbio para todos menos los nazaríes.
- **PAGE-4:** «Cards next turn» coincide con el reparto: una carta menos por cada guerra exterior de Francia, el Papado inactivo y Roma se suman, y Argel cuenta tras su Regencia.
- **EV4-1:** París no es objetivo de TM-053, TM-076, TM-081, TM-086 ni TM-094.
- **EV4-11:** *City State Rebels* ofrece las potencias natales actuales: sin Cataluña ni beltranejos rendidos; Nápoles según Ferrante; Argel según la Regencia. Los espacios nazaríes siguen dando un regular morisco tras la rendición (20.1).
- **EV4-12, EV5-11:** antes del Turno 4 los espacios bereberes no reciben disturbios, peste, refuerzos ni unidades desplazadas, y no cuentan como paso al buscar el espacio más cercano.
- **EV4-15:** un espacio con fortaleza construida puede ser objetivo de *City State Rebels*.
- **EV1-16, PLAY-2:** en *Joanna la Beltraneja*, el grupo (b) solo excluye espacios con unidades enemigas o beltranejas.
- **EV2-14:** Génova o Venecia en disturbios no cuentan por control en *Spice Trade*; la alianza sí.

### Lecturas tomadas

- **Carisma y disturbios (TAB-1, REGC-5):** 12.4 dice «may subtract 1 from a Ruler's Charisma». Las claves en disturbios se suman a las perdidas, aunque la ayuda musulmana solo habla de claves «controlled by another player».
- **Rosellón (PLAY-4):** pesan más el ejemplo, 18.5 y 22.1 que el texto literal de 9.4.
- **Retiradas (RULE-10):** una pila mixta sin otra salida puede retirarse a un espacio vedado solo a parte de sus unidades. Si está vedado a todas, no puede.
- **Tordesillas después de TM-107 (EV2-10):** la rendición de 22.1 se aplica de nuevo.
- **Naval (RULE-1):** los barcos otomanos cuentan como norteafricanos para la escolta de Primavera, el movimiento naval y la piratería.
- **Argel y Nápoles (EV4-11):** «independent» solo se ofrece mientras el espacio lo es hoy.

### Preguntas para el responsable (contestadas: diseño, sección 78)

- ¿Se pierde la carta por Ceuta, o la carta por Roma, si la plaza está en disturbios? Hoy se conservan.
- ¿Pueden los eventos que colocan unidades (por ejemplo TM-096) ponerlas en París? Reglamento 2.4 dice que no es «valid target for events»; hoy se permite a Francia.

## B. Rendición nazarí, Nápoles de Ferrante, desplazamientos

### Qué hace CASTLE ahora

- **SIM-1, EV2-4**: con Nápoles española, TM-034 pone dos regulares aragoneses. Las partidas que ya tenían las dos fichas inexistentes (`spain.inf.1`) se reparan solas al arrancar el servidor o en su próxima escritura: pasan a ser aragonesas donde estén; si Nápoles es ya de otro, se retiran. El diario lo dice (verbo de reproducción `system.tm_real_counters`).
- **RULB-1, EV2-5, EV4-6**: la Nápoles disuelta deja de ser potencia menor para siempre: ni declaración de guerra, ni comprobación, ni influencia, ni carta que la ofrezca; el Invierno no la devuelve.
- **RULA-11**: el cuarto puesto del segmento de titulares solo mueve marcadores que siguen en la tabla; si elige otro, se le rechaza y no pierde el movimiento.
- **REGC-2**: en TM-034 cambian primero de manos los espacios del reino y después se desplaza, de modo que nadie acaba en una casilla que iba a cambiar.
- **EV2-16**: una Otranto papal (u otra que no sea napolitana) no recibe independientes con TM-034.
- **RULE-3, REGC-13**: la rendición declarada se resuelve en el orden de 22.1: evacuación, *Morisco Uprising* sobre lo que España tenía antes, Alhambra (solo casillas de control nazarí) y, al final, el reparto. El turno no avanza hasta contestar los formularios.
- **REGC-3**: otro formulario abierto ya no deja pasar la rendición: espera también en la cola.
- **RULE-9, RULB-12, REGC-7**: Génova aliada de los nazaríes se desactiva del todo, con sus unidades (21.4), y el diario lo dice.
- **RULB-3**: tras la rendición el Musulmán no tiene marcador en Génova ni puede ganar influencia, competir ni recibirla cedida.
- **RULE-4**: *City State Rebels* no devuelve la condición de espacio natal a una casilla que la había perdido.
- **RULE-12**: tras la rendición no se usan marcadores españoles especiales, y los que queden pasan a normales.
- **RULE-2, REGA-1**: los nazaríes exiliados cuentan como norteafricanos en guerras y paces, formaciones, despliegue de Primavera, carta natal, desplazamientos y Gibraltar. Las casillas con marcador nazarí tras la rendición son de los moriscos, no de los exiliados.
- **RULB-4, RULB-5, EV1-10, RULE-13**: los acuerdos (milicia, espacios), los eventos (*Seed of an Empire*, TM-005) y el Tratado de Barcelona tratan los antiguos espacios nazaríes como natales castellanos. No se admite ningún acuerdo con los nazaríes eliminados.
- **RULC-10**: un líder rescatado o liberado sin espacio natal disponible espera en la pista de turnos (8.1) en lugar de desaparecer.
- **EV5-12**: TM-096 no crea unidades nazaríes tras la rendición: son norteafricanas.
- **EV6-4**: TM-113 ofrece también Zahara y Gibraltar bajo control musulmán.
- **EV6-8**: el Boabdil liberado con TM-112 no suma su mando al de El Zagal (`boabdil_freed`, opcional; una liberación anterior a este cambio no consta).
- **EV3-21**: una escuadra propia recuperada con TM-049 vuelve a ser la de su potencia (nazarí, catalana…), sin marca.
- **REGC-4**: la elección de destino tras un desplazamiento se revisa al abrir el formulario y al contestarlo: solo casillas que siguen siendo del jugador.
- **REGC-8**: TM-023 y TM-110 desplazan también los barcos, al puerto propio más cercano.
- **RULC-12**: el desplazamiento de líderes tras un asalto fallido usa la misma función que los eventos: España cuenta como una y, si no hay fortificada propia, sirve la de otra potencia del jugador.
- **EV5-17**: TM-100 desplaza de Alhama también a los líderes solos y a las potencias en guerra con Castilla.
- **RULE-8**: al morir Isabel (TM-038, jugada o forzada en Invierno) CASTLE hace los desplazamientos de 20.5: la pila de Fernando, luego las unidades castellanas en espacios natales aragoneses y las aragonesas en los castellanos (menos los cuatro espacios de Sicilia). Si hay varios destinos iguales, España elige. Sustituye a la frase de la sección de la ficha de Fernando «los desplazamientos de 20.5 siguen a mano».

### Lecturas tomadas

- **9.4 y los moriscos**: tras la rendición los moriscos están siempre en guerra con España, aunque España y el Norte de África estén en paz (9.4 habla de «otras potencias que Castilla y Aragón» como caso especial). Frente a Portugal y Francia siguen las guerras del Norte de África. Antes se leían como norteafricanos también frente a España.
- **20.5**: «units» son las unidades de tierra y los líderes de ejército (12.5), también las Órdenes Militares; las escuadras no se tocan. «Nearest» cuenta cualquier espacio natal controlado, no solo los fortificados. Si la pila de Fernando no está en un espacio natal castellano, España puede moverla a cualquier espacio natal aragonés controlado; por omisión se queda.
- **EV5-17**: la carta solo nombra a los nazaríes; se desplaza también a quien está en guerra con Castilla porque no pueden compartir el espacio. Quien no está en guerra se queda.
- **REGC-4**: cuenta como propia una casilla que controla el jugador, no solo la potencia exacta de la pieza.

### Preguntas para el responsable (contestadas: diseño, sección 78)

- **RULC-10 (pregunta 13)**: Boabdil, rescatado después de la rendición, espera en la pista de turnos. ¿Debe ir a una clave del Norte de África?
- **EV1-22 (pregunta 19)**: el líder español que está en Zahara cuando la toma *Muley Hacén Seizes Zahara* sigue allí; el diario ahora lo avisa. ¿Se elimina, se captura o se desplaza?
- **REGC-9 (pregunta 9)**: sin cambios. ¿Separa 9.4 a los antiguos aliados también en la caída de Roma y en *Muley Hacén Seizes Zahara*? Si la respuesta es sí, basta una llamada a `separate_at_war` en `rome._muslim_conquest` y otra en `events._zahara`.

## C. Titulares, vida de las cartas, impulsos y CP

### Qué hace CASTLE ahora

### Adónde va una carta y cuándo «ha ocurrido» su evento
- **REGC-1, EV2-2** (6.2, 20.5): *Cardinal Cisneros Regent* con Isabel viva no cambia el gobernante, no declara la guerra y va al descarte; quien la juega conserva los 3 CP de Evento Obligatorio. Vuelve al mazo o se fuerza en su Invierno.
- **REGC-6** (9.4): la guerra que abre *Cisneros* resuelve el combate naval inmediato en las zonas donde ya hay unidades de los dos.
- **EV2-9**: *Tordesillas* sin la Paz de Alcaçovas va al descarte, no fuera del juego.
- **EV2-11, EV1-2, EV6-1**: *Boabdil* sin coronar, *Island People's Pride* y *Bencomo* ya no se quedan sobre la mesa: van al descarte, o salen del juego si se cumple su condición. Las que una partida anterior dejó en la mesa vuelven en el siguiente barajado.
- **EV1-19**: *Island People's Pride* sale del juego si no queda ningún espacio canario independiente, también cuando el jugador tiene unidades allí.
- **EV6-6, EV6-7** (6.2): un titular cuyo evento no puede ocurrir no da CP; los de *Colón* y *Vasco da Gama* van al descarte.
- **EV2-1, EV2-8**: *Overseas Voyages*, *Algiers Regency* y *Cisneros* cuentan como ocurridas solo si su evento se ejecutó (la carta está fuera del juego). Descartadas, o en cuarto lugar de los titulares, no. Forzada en Invierno, *Overseas Voyages* cuenta para el paso 18.7 de ese mismo Invierno.
- **EV1-A1, RULA-3** (10): las cartas de Titular y de Apoyo no pueden recuperarse del descarte hasta que termina el segmento.
- **EV1-4** (TM-005): la carta recuperada puede jugarse en ese mismo impulso (ninguna otra) o conservarse. Sigue vigente que no se juega como evento si ya se jugó así en el turno.
- **EV1-7** (6.1): *The Alhambra of Granada* en un asalto cuenta para las dos cartas natales del turno.

### El titular como impulso (10)
- **EV1-3, EV4-5**: los movimientos navales gratuitos mantienen abierto el titular; su jugador lo termina aunque le queden.
- **EV1-A2, EV5-6**: los guanches y la Amenaza a Roma también funcionan con los CP de un titular.
- **RULA-9**: el segundo puesto decide el sacrificio de Admin antes de ejecutar su evento (el moderador no está obligado). Si su gobernante no puede pagarlo, no se le espera.
- **EV1-6**: *Power of the Crown* no cancela *Tanto Monta* jugada como titular.
- **EV5-2**: *Ruler Falls Ill* como titular pregunta el jugador y aplica el efecto. **EV5-3**: su ruta exige el impulso propio, como cualquier evento.
- **EV3-2** (6.1): con los titulares revelados, las cartas de respuesta «en cualquier momento» solo se admiten mientras un titular en ejecución haya dado CP; las de combate siguen en su panel. La mano y el servidor dicen lo mismo.
- **RULA-5**: Francia no firma los tratados de Senlis ni de Barcelona ampliando un titular ni un impulso terminado.

### De quién son los CP y qué pagan
- **EV2-3, EV4-2** (11.0): los 6 CP de *Algiers Regency* y de *Holy War* son del musulmán, juegue quien juegue la carta. Los gasta en el acto, sobre el impulso ajeno (también en un titular), y los termina con «End impulse»; después sigue el impulso de quien jugó la carta. No le consume su impulso de la ronda. Con *Algiers Regency*, quien la juega conserva los 3 CP de Evento Obligatorio; con *Holy War*, un cristiano no recibe CP.
- **EV1-8**: los CP limitados por la carta (TM-012, TM-019, TM-033) no pagan otra cosa tampoco en el mapa. **EV1-23**: el motivo nombra a los guanches o las acciones navales, según la carta.
- **RULA-1, EV5-4**: ni un recurso ni un tratado amplían un impulso cancelado por *Witchcraft*; ningún recurso amplía el de *Supply Shortage*.
- **EV4-13** (11.0): en *Albuquerque*, quien juega la carta elige la opción; Portugal decide el lugar de la Nao, la potencia menor y la comprobación.
- **RULD-A1** (16.7): la Nao que está en un asentamiento permite jugar *Colón* y *Vasco da Gama*.
- **RULA-2** (11.0): quien CASTLE pasó por quedarse sin cartas vuelve al orden de impulsos al recibir una carta (un recurso solo no basta). Quien pasó por decisión propia vuelve solo si recibe un Evento Obligatorio. Nunca después de empezar el Invierno.

### Lecturas tomadas
- Un Evento Obligatorio que no puede ocurrir da sus 3 CP en la Fase de Acción y ninguno como titular.
- La carta recuperada con *Tanto Monta* se juega con su propio impulso en el diario; como titular, la carta solo se conserva.
- Al volver un jugador durante el impulso de otro (carta recibida o «Resume»), el siguiente se calcula de nuevo en el orden musulmán, Portugal, España, Francia.
- «En respuesta a los CP que otro evento ha dado» incluye los CP del titular de cualquier jugador, también el propio.
- *Supply Shortage* solo impide ampliar con un recurso: las ampliaciones de España sin recurso (16.3, 20.9) y los tratados siguen permitidos, según el texto de la carta.

### Preguntas para el responsable (contestadas: diseño, sección 78)
- **EV1-20**: ¿los CP que da un Evento Obligatorio sustituyen a sus 3 CP o se suman? Queda como estaba: el musulmán que juega *Algiers Regency* recibe 6, no 9.
- *Tanto Monta* como titular: ¿puede jugarse la carta recuperada dentro del segmento de titulares?
- ¿Puede Francia firmar un tratado en su turno de impulso antes de jugar una carta? Queda como estaba (permitido).

## D. Guerra en tierra, asedios, cartas de combate

### Qué hace CASTLE ahora

- **PLAY-5** (11.1): con un movimiento, una intercepción, una batalla, un asalto o una piratería sin resolver, un jugador no puede hacer otra acción ni prolongar su impulso con un recurso con CP (409, con el motivo; el menú de acciones lo muestra igual). Siguen valiendo las respuestas de la propia secuencia, las cartas de combate y de respuesta, las cartas «en cualquier momento», el canje de *Holy War*, desmontar caballería (5.3) y añadir pilas a un Movimiento Naval. No obliga al moderador, ni a nadie si la partida tiene las reglas sin exigir.
- **RULC-1** (13.3): el líder que queda solo cuando sus unidades evitan la batalla ya no es preguntado; en un espacio sin fortificar es capturado, con su PV si es la primera captura.
- **RULC-2** (15.1, paso 4): quien controla la fortaleza defiende el asalto aunque no haya nadie dentro: juega sus cartas de combate, y *The Alhambra of Granada* si el espacio es nazarí.
- **RULC-5** (13.2): se puede interceptar hacia una fortaleza asediada y vacía; solo lo impide que haya unidades asediadas.
- **RULC-7** (16.1, paso 4): en el mar, quien intercepta con varias pilas elige cuál lo intenta primero.
- **RULC-8** (14, paso 11): el vencedor que no supera a los refugiados se retira según 15.3, no a un espacio con unidades neutrales.
- **RULC-9** (12.2): un líder enemigo solo no impide la acción de control.
- **RULC-A1** (15.3): los líderes que los sitiadores dejan atrás se retiran como una pila con el asedio roto (un destino: al momento; varios: elige su jugador; ninguno: capturados).
- **REGA-3**: si el moderador cierra una batalla de socorro, las unidades que se quedaron dentro vuelven al mapa.
- **REGA-5** (13.3): la marca de batalla perdida va con las unidades que evitan la batalla.
- **REGA-6** (13.2): tras una intercepción con éxito solo puede seguir intentándolo la misma potencia mayor (con sus menores aliadas; los moriscos cuentan como nazaríes).
- **REGA-9** (13.1): no se entra donde un enemigo asedia a otro aunque haya un aliado neutral del sitiador, y nunca se trata como socorro si no hay nadie del bando propio asediado.
- **REGA-11** (TM-059): la marca de *Torrential Rains* se queda con las unidades que ya movieron.
- **REGA-12**: *Treachery!* se anota una sola vez en el diario.
- **EV3-3** (TM-059): sin ventana de *Torrential Rains* antes de los asaltos de *Master of Siege Artillery*, *Sabotaged Port Entrance* y *Treachery!*
- **EV3-4** (TM-051): *Leadership* repite solo los dados que no contaron como impacto: no el 4 que acertó, y sí el 5 con *Favorable Terrain*.
- **EV3-5** (TM-051): tras un *Surprise Attack*, ese bando decide *Leadership* después de su tirada y antes de la del rival; ya no después.
- **EV3-6** (15.3): si una carta o el canje de *Holy War* rompe el asedio antes de los dados, no hay asalto y la pila se retira.
- **EV3-7** (TM-061): las milicias que añade el atacante entran en el asalto hasta completar una formación (5.1).
- **EV3-8** (14): un bando sin unidades antes de los dados no tira: el otro se queda el espacio y sus líderes son capturados (o entran en su fortaleza, 13.3).
- **EV3-9** (TM-045): cuenta la caballería de quien juega la carta; 2 bajas solo por cada caballería francesa del jugador francés; el rival elige las bajas sin la proporción del paso 8.
- **EV3-10** (14, paso 8): si los dos bandos quedan eliminados con un *Surprise Attack*, el que tiró más dados (o el defensor, si empatan) conserva una unidad, aunque la hubiera perdido antes de tirar.
- **EV3-11** (TM-051): solo se sacrifica un líder propio, no el de un aliado; se comprueba antes de gastar la carta.
- **EV3-18** (15.1): «un asalto por impulso» mira el impulso en curso, sea de quien sea.
- **EV3-19** (TM-052): «asediado en este mismo impulso» mira también el impulso en curso. Sigue siendo un aviso, no un rechazo.
- **EV3-23** (TM-050): *Cavalry Pursuit* solo alcanza a las unidades que evitaron la batalla.
- **EV3-A1** (6.1, 11): *Treachery!* por la vía del asalto respeta el turno y el impulso, como desde la mano.
- **EV4-3** (TM-079): se pregunta al musulmán por el canje antes de los dados y después de las bajas de cada batalla campal, y antes de cada asalto; tras un asalto se ofrece al terminar, como antes. Uno por combate.
- **EV5-1** (20.4): al firmarse la Paz de Alcaçovas terminan los asedios entre Portugal y España, y sin guerra no hay asalto.
- **EV2-15** (TM-042): el dado extra del Gran Capitán ya no cuenta como de regulares.

### Lecturas tomadas

- EV5-1: con la paz, los sitiadores se retiran como en 15.3 (una casilla legal, al momento; varias, elige su jugador); **sin ninguna, se desplazan (12.5)**: una paz no elimina a nadie.
- EV3-5: el bando de *Surprise Attack* ya no puede jugar *Leadership* después de la tirada rival.
- EV3-7: si no caben todas, entran tantas milicias como admita la formación, contando a sus líderes.
- EV3-8: sin unidades en ningún bando, nadie captura: los líderes del atacante se desplazan (12.5) y los del defensor se quedan.
- EV3-10: vuelve una unidad regular si la había; la caballería que cargó, solo si no había otra.
- EV4-3: el canje se pregunta en un paso propio que siempre espera al musulmán, sin depender de su configuración de avisos.
- RULC-7: solo en el mar, que es donde lo dice la regla; en tierra sigue el orden de CASTLE.
- PLAY-5: un recurso sin CP (con efecto propio) no prolonga el impulso y no se rechaza.

### Preguntas para el responsable (contestadas: diseño, sección 78)

1. Paz de Alcaçovas: ¿los sitiadores se retiran según 15.3 y, sin casilla legal, se desplazan según 12.5 (lo hecho)? Es la pregunta 8 del informe.
2. Intercepción en tierra: ¿elige también el dueño el orden de sus pilas (RULC-7)?

## E. Cartas de respuesta, secreto, permisos y formularios

### Qué hace CASTLE ahora

- **SEC-1**: el estado público ya no lleva los identificadores internos de recursos y cartas; quien puede verlos (su dueño, el moderador) los conserva, y una corrección del moderador restablece los verdaderos al guardar.
- **SEC-2**: un titular elegido no se ve en el tablero de potencia ni en las cartas natales hasta la revelación.
- **SEC-3**: un jugador no mueve piezas a las casillas que no son del mapa ni desde ellas (pista de turnos, mazmorras, cajas de cartas) salvo lo que las reglas le dan (20.9: las milicias de Bretaña vuelven a una clave propia). El moderador lo puede todo.
- **SEC-4 y SEC-6**: resolver a mano una potencia menor o la sucesión de Boabdil es solo del moderador; CASTLE lo hace por las reglas.
- **SEC-7**: un jugador no escribe a mano líneas oficiales del diario.
- **SEC-10**: el diario dice cuántas cartas da Francia por el Tratado de Barcelona, no cuáles.
- **SEC-11**: cada respuesta de una secuencia lleva la marca de su pregunta; si ya está contestada, 409 y no decide la siguiente. Una respuesta sin marca (página antigua) se admite.
- **SEC-12**: las rutas que cambiaban una partida terminada la rechazan (el moderador sigue pudiendo).
- **SEC-13**: los valores mal formados reciben un 400 o 422 con su motivo, no un error 500.
- **SEC-14**: guardar algo privado no cambia la marca pública de sincronización ni avisa a los demás.
- **EV2-18**: un movimiento a una zona oceánica que no existe se rechaza.
- **EV3-1** (6.1, 11): las cartas de respuesta y de combate solo se juegan en la Fase de Acción (o en el evento titular en curso).
- **EV3-12** (TM-058): *Strategic Foresight* no se acepta justo después del impulso propio.
- **EV3-13** (TM-058): su impulso de 3 CP puede ampliarse con un recurso.
- **EV3-14** (6.1): tras cada acción de ese impulso se abre el momento para cartas de respuesta.
- **EV3-15** (TM-062): si *Witchcraft* cancela una carta de respuesta o de combate que era el impulso, ese impulso queda gastado: 2 CP y sin otra carta.
- **EV3-16** (TM-062): *Witchcraft* puede responder a las cartas jugadas en las ventanas (047, 048, 050, 051, 052, 054 a 057, 059) y a los asaltos inmediatos. La jugada espera; si se cancela, la carta se descarta y la ventana sigue; si no, se resuelve.
- **EV3-17**: tras declinar *Witchcraft*, TM-058 y TM-060 abren el momento siguiente.
- **EV3-20** (TM-049): la escuadra capturada conserva su propio marcador, a las órdenes del captor, y sus marcas la siguen a donde vaya; eliminada, vuelve a su dueño. Las capturadas antes, en partidas guardadas, conservan también sus marcas al moverse.
- **EV3-22** (TM-049): ventana de *Boarding and Capture* antes de los combates de una zona marítima, una vez por zona, con el grupo «Boarding and Capture» de la gestión de cartas de respuesta.
- **EV3-24** (TM-057): *Sea Fog* cierra la zona a intercepciones durante todo el impulso.
- **EV3-25** (TM-047): *Admiralty* pregunta si *Kemal Reis* se une.
- **EV3-26** (TM-053): la pila cuenta entera, aunque sea de varias potencias amigas, y se elige qué milicias se van; de la segunda, una o dos.
- **EV3-27** (TM-066): *Abencerrajes* toma hasta 6 milicias de toda la formación musulmana (nazaríes y norteafricanos solo con un líder de ambos, 5.1).
- **EV3-31** (TM-053): nuevo grupo «Nobles Return Home» en la gestión de cartas de respuesta, para los momentos fuera de un combate. Por omisión, como los demás grupos.
- **EV2-7** (TM-042, 20.9): en el mar, un dado más con el Gran Capitán presente; en la Guerra Otomano-Veneciana se pregunta por *Arquebusiers* antes de los dados a quienes tienen unidades en la carta, según su gestión de cartas de combate.
- **PAGE-1**: lo elegido y no enviado en un formulario (listas, casillas, opciones, números, acuerdos abiertos) sobrevive a los redibujados, mientras siga ofreciéndose; otra pregunta, otro turno o el envío empiezan de cero.
- **PAGE-3** (9.1): al devolver un líder se elige su destino, y el acuerdo lo nombra antes de firmarse.
- **PAGE-5** (16.6): «Found settlement» ofrece a cada jugador solo sus Naos; al moderador, todas con su dueño.
- **PAGE-6**: el canal en vivo se admite con el final pendiente de confirmar.

### Lecturas tomadas

- «Pila» (TM-053): las unidades de potencias amigas entre sí que están en el mismo espacio.
- Pasar cuenta como impulso propio para TM-058.
- Gran Capitán «presente» en un combate naval: su ficha está en el lugar del combate.
- Las milicias de Bretaña vuelven a una clave natal que su potencia controle.
- TM-049 antes de un combate naval: se pregunta una vez por zona, antes del primer combate de ella, y solo en la Fase de Acción.

### Preguntas para el responsable (contestadas: diseño, sección 78)

- 9.1 no dice quién elige el destino del líder devuelto: ahora lo propone quien ofrece el acuerdo y el otro lo ve antes de aceptar.
- *Witchcraft* no puede responder a *Power of the Crown* jugada como respuesta (TM-008) ni a *Arquebusiers* en la Guerra Otomano-Veneciana. ¿Se quiere también ahí?
- Un movimiento a mano de un líder solo en Invierno no se comprueba (fuera de estos hallazgos).

## F. Mar, océano e Invierno

### Qué hace CASTLE ahora

- **REGB-1**: los 6 CP de la *Algiers Regency* invernal son un impulso propio, solo para movimientos navales y piratería. El panel del mapa los cuenta y el paso los cierra; lo no gastado se pierde.
- **REGB-A1**: nadie vuelve a casa ni sigue con los demás pasos del Invierno hasta que ese paso de Argel se ha jugado (18.1 va primero).
- **SEC-5**: un jugador ya no aplica los eventos obligatorios del Invierno en la Fase de Acción. El moderador sí.
- **REGB-10**: si el moderador los aplica antes de tiempo, el paso de Argel llega igualmente en el Invierno.
- **SEC-8, caso 1**: ningún paso del Invierno se marca «a mano» antes de que empiece el Invierno.
- **REGB-2, REGB-3**: con una secuencia abierta (movimiento naval declarado, batalla…) o con bajas de peste por elegir, no se ejecuta otra acción pagada: se rechaza con 409.
- **REGB-4**: la pila que se suma a un movimiento naval desde un puerto con peste también tira. Si hay bajas que elegir, se une después de elegirlas.
- **REGB-5**: la escolta pagada que sale de un puerto con peste tira. Tras el dado, la acción no se deshace.
- **REGB-6**: en la vuelta a casa, una unidad de la potencia anfitriona ya no abre la clave a las visitantes.
- **SIM-3**: el paso 18.5 hecho a mano rechaza el exceso en una casilla donde solo pueden quedarse algunas unidades.
- **PAGE-2**: el dueño elige qué unidades se lleva el desgaste; si no elige, caen las más baratas.
- **REGB-7**: la batalla que el moderador cierra en un estallido de guerra no vuelve a abrirse en esa zona.
- **REGB-8, RULA-8, RULC-6**: un líder naval no se queda solo cuando se vacía su puerto. En el Invierno va con los barcos (si hay varios destinos, elige el jugador). En Primavera no se ofrece como escolta la última escuadra. No se intercepta con los últimos barcos sin llevarlo.
- **REGB-9**: los barcos de la otra potencia de quien mueve, si ya están en la zona, impiden interceptar.
- **REGB-A2**: en el Invierno, un líder solo se mueve a mano con unidades que salen de su casilla o a casa.
- **RULA-6**: si hay varias casillas del mejor rango (8.1), o varios puertos propios para un líder naval, se pregunta al dueño dónde entra.
- **RULA-10**: ninguna escolta sale de Sevilla ni llega a ella sin controlar Jerez.
- **RULC-3**: un líder naval solo en una casilla sin fortificar va a la pista de turnos cuando entran unidades terrestres enemigas (13.1). El diario lo dice.
- **RULD-1**: el dueño elige en la página las bajas de la peste y CASTLE las retira. Ya no basta con decir «ya las quité».
- **RULD-2**: los marcadores de peste se retiran al acabar las tiradas de peste del Invierno.
- **RULD-5**: la milicia que se disuelve se elige por casilla y por potencia. La que un líder conserva no se ofrece.
- **RULD-3**: los jugadores no tiran la Tabla de Muertes antes de tiempo: CASTLE la tira al terminar la fase. El moderador puede adelantarla.
- **RULD-4**: la carta robada por piratería no se juega hasta un impulso posterior, ni como CP, ni como evento, ni como respuesta. Qué carta es no se envía a nadie.
- **RULD-6**: una nao que está en un asentamiento puede volver a la caja de naos construidas, con su recurso. Por defecto se queda.
- **RULD-A2**: una clase de unidad repetida en una petición se suma; no permite pasarse de lo disponible.
- **EV1-1, EV2-6**: el sucesor de un rey que no está en el mapa entra como líder recién llegado, en una casilla propia. Si no hay ninguna, espera en la pista de turnos.
- **EV1-9**: un rey muerto en cuarentena no vuelve: entra su sucesor.
- **EV4-4, TAB-2**: con *Experienced Pilot* no hay controles de navegación en el Invierno. El formulario lo dice en cada opción.
- **EV6-12**: los eventos de viaje no son jugables sin fichas de asentamiento en la reserva (16.6).
- **PAGE-7**: el panel del Invierno cita el número real del paso que se espera.

### Sin cambio

- **SEC-8, caso 2**: «Done by hand» con los dados ya tirados sigue como estaba (la salida a mano de las tiradas del Invierno está documentada como decisión de diseño).

### Lecturas tomadas

- 16.1: la vuelta a casa del Invierno y la intercepción cuentan como movimiento naval, así que el líder acompaña a los barcos que vacían su puerto. Si todos los barcos se pierden, el líder va a un puerto propio.
- 13.1: el líder naval solo se comprueba tras cada escritura, así que también vale para lo que coloque el moderador.
- Un rey sustituido mientras está capturado, en cuarentena o en la pista de turnos: su sucesor entra enseguida, no hereda esa situación.
- TM-075: el Piloto ahorra también el control +2 de la nao que vuelve y el de su escolta («does not have to make any Navigation Checks»).
- 16.4: «future impulse» es cualquier impulso posterior, también el de otro jugador (para jugarla como respuesta).
- 16.6: un viaje sin fichas disponibles no se puede jugar, en vez de jugarse sin fundar.

### Preguntas para el responsable (contestadas: diseño, sección 78)

- ¿El líder naval cuyo puerto se vacía en el Invierno debe ir con los barcos (lo hecho), o ir a la pista de turnos según 5.1 («Remove a naval leader from the map if there are no longer naval units present»)?
- ¿La última escuadra de un puerto con líder naval puede escoltar en Primavera si el líder se retira, o no puede (lo hecho)?
- ¿Puede cerrarse «a mano» una tirada de Invierno cuyos dados ya han salido (SEC-8, caso 2)?

## G. Cartas de evento y Papado

### Qué hace CASTLE ahora

- **EV4-7** (TM-069): los impactos de *City State Rebels* pueden eliminar escuadras; la escuadra perdida va a la pista de turnos (17.3) y, sin unidades de ningún tipo, la casilla se rebela.
- **EV4-8** (TM-071): primero se elige la formación (si hay más de una) y después 3 de sus unidades, o todas si tiene menos.
- **EV4-9** (TM-074): se piden 2 descartes o los que haya, sin contar cartas natales ni eventos obligatorios. La página muestra casillas de verificación cuando hay que elegir varias cartas de la mano: antes solo dejaba una y el servidor rechazaba la respuesta (también en *Isabella Dies*).
- **EV5-7** (TM-096): el límite de 4 unidades vale solo para la pila sitiada, no para el campamento del sitiador.
- **EV5-8** (TM-096): ni escuadras ni corsarios en un puerto donde el jugador está sitiado.
- **EV5-9** (TM-096): la caballería nazarí cuesta 2 CP.
- **EV5-10** (TM-096): artillería solo en casillas donde construyen Aragón o Francia.
- **EV5-13** (TM-096, TM-101): el jugador musulmán puede comprar corsarios (1 CP) y Francia artillería en Canarias.
- **EV5-A1** (TM-096, y por la misma regla TM-101): no se construye en una casilla ocupada por unidades enemigas, salvo asedio.
- **EV6-3** (TM-120): Francia toma el control de las casillas italianas independientes sin tropas al jugar la carta, y después elige entre todas las suyas. El control queda aunque no haya dónde poner a Borgia.
- **EV1-11** (TM-008): las unidades añadidas a una guerra exterior respetan el límite de la carta (20.9).
- **EV1-12** (TM-007, TM-010): pueden ir varios líderes; el tamaño se cuenta con uno solo (5.1), el que más admita.
- **EV1-13 / EV1-14** (TM-012): una casilla por unidad, y el recurso de Tlemcen se toma aunque no haya casilla para las unidades.
- **EV1-15 / RULB-7** (TM-002): la potencia menor que se resuelve debe ser distinta de la que recibe influencia.
- **EV1-17** (TM-003): no se añaden unidades donde hay unidades enemigas.
- **EV1-18** (TM-010): una casilla francesa sitiada no pasa de 4 unidades (se rechaza); el campamento sitiador no tiene límite.
- **EV2-12**: un nuevo Papa desplaza también las unidades de una menor aliada de un cristiano.
- **EV2-13**: los dos movimientos de influencia no ofrecen marcadores ya resueltos, de la Nápoles disuelta ni de quien declaró la guerra a esa menor; si no hay ninguno, no se pregunta.
- **EV4-10 / EV5-14 / RULB-6** (TM-082, TM-089): los marcadores salen de «Resolved this turn» y se puede comprar influencia ese turno, pero la menor no vuelve a comprobar su estado (21.6).
- **EV4-14** (TM-087): valen las casillas fortificadas (también con fortaleza construida) que sean natales del dueño ahora: compartidas y adquiridas.
- **EV5-15 / RULB-11** (TM-109): los dos movimientos solo si Venecia cambia de aliado.
- **EV5-16** (TM-095): las escuadras de los defensores eliminados van a la pista de turnos.
- **EV5-18** (TM-103): una escuadra sola cuenta como unidad en Canarias.
- **EV5-20** (TM-097): no se ofrecen claves con disturbios o peste; si no queda ninguna, el resto de la carta sigue.
- **EV5-21** (TM-097): el despliegue de primavera se detiene también en quien no tiene tropas, si tiene una clave donde añadir el regular.
- **EV6-2** (TM-129): con ambas flotas hundidas, conserva una unidad (y gana) el bando que tiró más dados; con los mismos, el defensor.
- **EV6-5 / RULB-10** (TM-130): con el régimen de Borgia, el jugador musulmán puede usar los eventos de la bula.
- **EV6-9 / EV6-10** (TM-115): el PV se da por jugar el evento; las retiradas por dados son voluntarias.
- **EV6-11** (TM-128): solo se ofrecen las opciones con objetivo, y se exigen 4 niveles o todos los que haya. Jugada como evento sin ninguno, se rechaza. TM-073 tampoco ofrece desactivar si ninguna menor tiene aliado.
- **EV6-13** (TM-130): se rechaza como evento si no controlas el Papado.
- **RULB-8**: cada carta paga una vez una declaración de guerra.
- **RULB-9**: devolver Rávena o Roma da 1 PV también cuando la llegada del Papa termina el régimen de Borgia.
- **RULB-13**: al terminar el régimen, la casilla de una menor activa recibe el marcador de su aliado.
- **Además** (TM-083): sin carta que se pueda dar, *Missive between Kings* no abre un formulario sin respuesta.

### Lecturas tomadas

- TM-007 y TM-010: el líder que fija el tamaño es el que más unidades admite.
- TM-071: una formación son las unidades no musulmanas de una casilla.
- TM-109 y TM-128: se pueden mover o reducir los marcadores de una menor ya resuelta; las cartas no lo excluyen.
- TM-097: la pausa de primavera es igual tenga o no la carta el jugador, para no revelar quién la tiene.
- TM-129: si los cristianos conservan una unidad, elige cuál quien gasta los CP, como en las demás pérdidas.
- TM-069: la escuadra perdida en la revuelta se trata como perdida en combate (17.3).

### Preguntas para el responsable (contestadas: diseño, sección 78)

- Tras *Lorenzo the Magnificent*, ¿puede una menor ya resuelta volver a comprobar su estado ese turno? Hoy, no.
- TM-096 y TM-101: ¿elige el jugador cuál de sus potencias construye en cada casilla? Hoy lo fija la casilla.
