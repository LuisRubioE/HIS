# TM: la cuarta auditoría (28 de diciembre de 2026)

Una revisión externa encontró 102 defectos distintos (1 alto, 17 medios, 84 bajos) y 20 casos dudosos. Aquí consta, por causas,
qué hace CASTLE ahora y las lecturas tomadas. Las siglas son las del informe. Pruebas: `backend/tests/test_tm_audit4_a.py` a
`test_tm_audit4_g.py` y `test_tm_rulings_1228.py`. Las decisiones del responsable están en la sección 87 de
`CASTLE_FASE2_DISENO.md` y prevalecen sobre lo que aquí se diga.

## A. Órdenes repetidas, esperas, cambios de asiento y moderador

- **PAGEC-A1** (todos los juegos): una petición que el navegador reenvía por su cuenta, con el mismo identificador y el mismo contenido, no se ejecuta otra vez: recibe la respuesta de la primera, también si las dos llegan a la vez. Las respuestas se guardan un día en `castle_request_answers` (migración 0016), en la misma transacción que la orden. Si la primera respuesta no llegó a guardarse (servidor caído), la copia recibe «This was already done…» y la página vuelve a leer la partida.
- **CORA-1**: con una pregunta abierta no se decide un pase si se debe una carta (*Mercenary Militia* y otras): el botón Pass lo dice. Un pase decidido antes, en una partida guardada, se anula si al llegar su momento se debe una carta, y solo lo sabe su jugador.
- **CORA-3**: el Tratado de Barcelona (vía a), el de Senlis y la guerra al Papado esperan al momento de cartas de respuesta posterior a la última acción. Antes del propio impulso siguen siendo posibles (4.4).
- **CORA-4**: el Invierno no empieza mientras algo está sin contestar (el evento de la última carta, una batalla); empieza solo en cuanto se contesta.
- **CORA-5**: el pase automático de quien se queda sin cartas cierra la Fase de Acción si era el último.
- **CORA-7**: un tratado que Francia firmó antes de jugar la carta cuenta para el límite de uno por impulso, también en partidas guardadas antes de que se anotara.
- **CORA-8**: se abre el momento de cartas de respuesta tras la tirada de Cartografía, la retirada de un puerto o de un asedio, un viaje de nao que termina sin mover nada, el combate de una guerra exterior y un movimiento que la peste deja sin unidades.
- **CORA-9**: un jugador no desmonta caballería en una partida que no está en curso (terminada, por ejemplo); el botón desaparece. El moderador sí puede.
- **COMPAT-1** (TM e IE): quien recibe un asiento tiene sus propios recordatorios, hasta tres, contados desde que se sienta. El reloj del moderador sigue sumando por potencia.
- **COMPAT-2** (todos los juegos): las cartas enseñadas a una potencia las lee quien ocupa su asiento ahora; quien lo dejó, no.
- **COMPAT-3** (todos los juegos): una partida borrada no se lee ni se cambia por ninguna ruta hasta que un administrador la restaura. La página abierta lo dice y ofrece volver a «My Games».
- **COMPAT-4**: el diario dice que *Treachery!* eliminó a la guarnición, dónde y cuántas unidades.
- **COMPAT-5** (TM e IE): al arrancar el servidor se vuelve a preguntar a quién espera cada partida activa; la lista de partidas y los recordatorios coinciden con la barra. No se avisa a nadie en ese momento.
- **MOD-1**: una carta que el moderador mueve entre sitios ocultos (una mano, el mazo, un botín) solo se nombra a quien la tenía, a quien la recibe y al moderador. Si sale de un sitio a la vista o va a él, se nombra como antes. Lo mismo para la carta que CASTLE devuelve sola a una mano.
- **MOD-2**: apagar o encender las reglas exigidas, la resolución de los movimientos contra el enemigo o la espera de «Ready» deja una línea en el diario.
- **MOD-4**: si el moderador mueve una carta elegida para los eventos cabecera antes de revelarlos, esa elección se deshace y su jugador elige de nuevo las dos. Si la mueve ya revelada, su puesto se puede pasar (lo hacen su jugador o el moderador) o la carta se devuelve y se juega. La lista del moderador marca esas cartas y pregunta antes de moverlas. Una partida ya detenida así continúa.

**Lecturas tomadas**

- MOD-2: se ha tomado que G4 y el patrón de IE obligan también a los ajustes de TM. Solo se anota lo que cambia.
- MOD-4: el puesto cuyo evento cabecera se movió no se pasa solo: hay que pulsar el botón, para que el moderador pueda devolver la carta. Los PV y el dado del puesto se conservan.
- COMPAT-1: un cambio de asiento sin cambio de persona no reinicia nada.

## B. Potencias, claves y líneas de comunicación

- **RBD-1**: en el regreso de Invierno (18.5) ningún líder francés salvo *Anjou* acompaña a sus unidades a un espacio natal catalán antes de la rendición de Cataluña (20.8). Las unidades sí pueden ir. Por defecto el líder va a una clave natal.
- **RBD-2**: con las Coronas separadas (20.5), el Invierno ya no ofrece ni propone espacios de Italia a los castellanos que están fuera.
- **RBD-3**: antes de Zahara, ni el Invierno ni un desplazamiento (12.5) llevan a Gibraltar unidades aragonesas o norteafricanas; *Ferdinand* sí puede ir (20.1).
- **RBD-4**: desde la muerte de Ferrante, L'Aquila (Francia) y Atella (España) son destino del regreso de Invierno desde cualquier espacio, como si fueran claves natales (21.7): cuatro unidades, o una formación del tamaño de un solo líder presente. CASTLE las ofrece, pero no las propone si hay una clave natal.
- **RBD-8**: Tui es una clave en todas las reglas mientras la tienen los beltranejos (2.1, 20.4): fortificada, con asedio y asalto, refugio, clave natal beltraneja en Invierno y marcador cuadrado. Al perderla vuelve a ser espacio simple. Su PV se cuenta con el de las demás claves, una sola vez.
- **CORB-1**: tras Alcaçovas, los beltranejos (y Cataluña, si Francia está en paz con España) siguen cortando la línea de la Mesta: son enemigos permanentes de Castilla (9.4).
- **CORB-2**: una potencia menor aliada de Portugal deja de ser amiga de los beltranejos al firmarse Alcaçovas, y la aliada de España no es amiga de los moriscos, igual que su potencia mayor (9.2).
- **CORB-3**: dos potencias menores del mismo aliado están en el mismo bando al retirarse de un asedio roto (15.3).
- **CORB-4**: una alianza entre España y los nazaríes suspende el combate en Gibraltar (9.2).
- **CORB-6**: en un Despliegue de Primavera mixto, cada unidad se juzga por las guerras de su propia potencia (10).
- **CORB-7**: la acción de control de los moriscos ya no toma prestada la línea de comunicación de los nazaríes rendidos, que pasaba por España (12.1).
- **CORD-1**: tras Alcaçovas, los espacios portugueses ya no son camino seguro para los beltranejos en Invierno, ni al revés (18.5, 20.4).
- **RBB-5**: la línea de comunicación nace solo en un puerto canario del propio jugador, no en el de un aliado (12.1).
- **EXAM-1**: en Alcaçovas, el Tratado de Barcelona, los tratos entre jugadores y TM-107, primero cambian de manos todos los espacios y después se desplaza a las unidades, una sola vez. El orden de las condiciones de un trato ya no importa.
- **EXAM-2**: si Alcaçovas se firma en el Turno 2, Isabel y Afonso se casan en el acto (20.4). En una partida que la firmó antes de este arreglo, se casan en la siguiente Fase de Matrimonios.
- **FAQB-3**: *War Preparations* admite también las claves que controla un aliado (2.2).
- **RBC-4**: un líder naval vuelve de la cuarentena de la peste a un puerto natal, como desde la pista de turnos (8.1).

Lecturas tomadas:
- El límite de L'Aquila y Atella («a single leader present») exige que el líder esté allí; sin él, cuatro unidades.
- En la clave de un aliado, el regular de *War Preparations* es de la primera potencia del jugador que es amiga allí y puede entrar: Castilla antes que Aragón, Norte de África antes que los nazaríes, Portugal antes que los beltranejos.

## C. Guerra terrestre

- **CORC-1** — Guarnición derrotada de dos dueños (14.1): si el único espacio de retirada está cerrado para el segundo dueño, su respuesta se acepta; lo que no cabe dentro se elimina y el diario dice quién quedó fuera. Una partida ya bloqueada ahí se desbloquea con responder de nuevo (la pregunta guardada sirve tal cual). El rechazo se mantiene si hay otro espacio abierta para esas unidades.
- **CORC-A1** — En ese mismo caso, sin sitio dentro, el formulario avisa de que el espacio está cerrado para ellas y propone meter dentro a los líderes.
- **CORC-3** — Una sola función (`engagement.remove_units`) devuelve las unidades perdidas de más por falta de fichas (5.3), y todos los que la llaman lo escriben en el diario: Los nobles vuelven a casa, Milicias mercenarias, licenciamiento del invierno, peste, Guerra Santa, Maximiliano, retiradas y eventos.
- **CORD-5** — Las preguntas de pérdidas del invierno (peste y milicia), la peste de primavera, la peste de un movimiento y los eventos avisan, antes de elegir, de qué elección cuesta más unidades.
- **CORE-15** — Hambruna y los demás eventos que quitan unidades de varias clases las quitan de una vez por espacio: no se pierde ninguna más de las que obligan las fichas, y se avisa y se anota.
- **CORC-2** — Peste al salir de un espacio (13.1): las tiradas y las pérdidas valen aunque la falta de fichas se lleve al resto, o aunque el movimiento ya no sea posible con los que quedan. Se cobran los PC, los que quedan no se mueven y el diario lo dice.
- **CORC-A2** — Milicias mercenarias (TM-061): donde España controla el espacio se ofrecen milicias de Castilla y de Aragón, que son las que tienen ficha; ya no «milicia de España».
- **CORC-4** — TM-061: donde están los otomanos, la milicia que se ofrece es la norteafricana (los otomanos no tienen fichas de milicia).
- **CORC-6** — TM-061, segunda opción: las hasta cinco milicias que cambian de bando pueden salir de varias potencias del rival.
- **CORC-5** — El límite de una guerra exterior (20.9) vale también para la milicia que cambia de bando con TM-061.
- **RBB-1** — Los guanches no hacen prisioneros, los mueva quien los mueva (14 paso 9, 15.1 paso 9, 21.8): un líder que encuentran solo, o que se queda solo al evitar batalla los suyos, va a la pista de turnos, sin PV para nadie.
- **RBB-2** — Fuerza de socorro derrotada (15.2): su jugador reparte las pérdidas entre los sitiados y la fuerza de socorro cuando hay más de un reparto posible. CASTLE pregunta cuántas de las supervivientes vuelven a entrar; si no queda nadie de la fuerza de socorro, sus líderes son capturados.
- **RBB-4** — Al vencer en campo abierto a quien sitiaba una clave independiente, el asedio nuevo se anota contra los que están dentro, no contra el derrotado. Si ese asedio se rompe sin retirada posible, los líderes van a la pista de turnos. Vale también para asedios guardados antes.
- **FAQB-1** — Un asalto que Lluvias torrenciales impide no cuenta como el asalto del espacio en ese impulso: Entrada saboteada al puerto puede traer el suyo. Otro asalto normal sigue prohibido por la lluvia. Por confirmar.
- **FAQB-2** — En un asalto inmediato con carta, quien la juega elige la formación entre las unidades del sitiador, también si es otro jugador; la página la ofrece. Por confirmar.

### Lecturas tomadas, pendientes del autor o del dueño

- **CORC-5** — ¿El límite de la guerra exterior frena también a la milicia que cambia de bando? Se aplica («a major power may never exceed the indicated limit»). Se cambia en un solo sitio: `battle.check_resp`, rama `switch`.
- **FAQB-1** — ¿Puede la misma espacio recibir el asalto de TM-055 tras la lluvia? Se permite. Un solo sitio: `assault._not_assaulted`; sin esa llamada, el asalto anunciado cuenta.
- **FAQB-2** — ¿Quién elige la formación, el sitiador o quien juega la carta? Se deja a quien la juega. Un solo sitio en el motor: `assault.start`.

## D. El mar y las naos

- **CORD-4**: la batalla naval al estallar una guerra (9.4) solo enfrenta a los barcos de las potencias de esa guerra. Las escuadras del Papado, de los beltranejos y de Cataluña, que tienen sus propias guerras, ya no abren ni entran en la de su aliado. Una partida guardada con una batalla así pendiente se desbloquea sola, y si detrás había una batalla de verdad, se abre.
- **CORA-2**: mientras esa batalla (o cualquier otra pregunta abierta) está sin resolver, esperan las declaraciones de guerra, los rescates, el espionaje, los eventos cabecera y el despliegue y las escoltas de Primavera. Los paneles dicen a qué se espera y apagan sus botones. Lo decidido por adelantado también espera y sigue solo al acabar. El moderador y las mesas sin reglas obligatorias no esperan.
- **RBC-2**: *Torrential Rains* detiene el transporte naval contra el que se juega (TM-059, 16.3): las unidades no salen del puerto y se pierden los PA de la acción y 2 más. La pregunta avisa de que lo impediría. Un movimiento por tierra de un espacio sigue adelante.
- **CORD-2**: los eventos de Colón y de Vasco da Gama usan las naos que controla el jugador: cuenta la que ha abordado y no la suya abordada por un rival (18.4, TM-049). La nao que funda pierde la marca de abordaje, también en la fundación normal.
- **CORD-3**: con dos naos en el mapa de exploración, el jugador puede retirar una para sacar una tercera (17.4): botón «Retirar» en la zona de la nao, en su impulso, si tiene una nao construida y PA para sacarla. La retirada no cuesta CP, va a la pista de turnos y pierde su carga.
- **RBC-1**: en los dados de piratería (16.4), Sevilla cuenta como puerto del objetivo solo si Jerez está abierta para él o para el pirata (2.4, 16.8).
- **RBC-3**: el asentamiento que funda el evento de Colón o de Vasco da Gama cuenta para el límite de uno por zona e impulso (16.6).
- **RBC-5**: la escuadra perdida por peste al salir de un puerto espera en la pista de turnos (17.3), también la escolta, en la acción y en Primavera.
- **RBA-1**: si un préstamo o *Boarding and Capture* deja a un líder naval sin barcos de su jugador en el lugar, el líder va a la pista de turnos (5.1) y el diario lo dice. El préstamo se admite.
- **RBB-3**: los barcos no evitan batalla ni se retiran a un puerto en revueltas (12.4), igual que con la peste. Sí pueden ir allí con un movimiento.

**Lecturas tomadas**

- En la batalla de 9.4, una escuadra papal, beltraneja o catalana que está junto a los barcos de su aliado no combate.
- Un evento cabecera cuya guerra abre una batalla conserva su turno: el siguiente espera a que acabe.
- Una nao solo se retira para sacar otra; no se retira sin más.

## E. Los eventos de las cartas

- **CORE-1**: TM-061 (como evento y en la ventana de batalla), TM-113 y TM-120 ya no ponen unidades en un espacio abierto con tropas enemigas (17.2). Los espacios bajo asedio siguen como estaban (TM-113 y TM-061 sí, TM-120 no). TM-061 se sigue pudiendo jugar en el espacio de la batalla en curso, donde hay una pila propia. La misma regla vale ahora para el puerto canario de TM-006. Todas usan `events._not_overrun`.
- **CORE-2**: quien asedia no está sitiado. TM-004, grupo (a), tira por los espacios donde asedian los beltranejos; TM-006 admite el espacio canario que asedia un líder castellano (solo unidades terrestres: el puerto es del sitiado).
- **CORE-4**: TM-108 ofrece las naos con sitio (dos recursos, uno si está dañada) que estén en el mapa de exploración, también en un asentamiento, y no las llenas.
- **CORE-5**: con dos naos en el mapa, TM-067 pone la nao en la caja de naos construidas y ya no pregunta por un asentamiento. Si no queda ninguna nao, el diario lo dice. TM-011 tampoco ofrece el asentamiento con dos naos en el mapa (5.2).
- **CORE-6**: TM-049 cuenta las escuadras de una potencia menor como de su aliado: se pueden capturar, sirven para compartir la zona y su aliado puede recuperarlas. También en la ventana previa al combate naval.
- **CORE-7** (con CORD-2): TM-121 y TM-126 ofrecen las naos que la potencia controla, y solo esas. Una respuesta de un formulario guardado con una nao que ya no controla se vuelve a preguntar. La nao capturada que funda pierde el marcador «Boarded», y su carga se descarta con ella.
- **CORE-13**: *Leadership* en un asalto repite también los dados fallados (1 y 2) de *Master of Siege Artillery*.
- **FAQB-5**: París es una de las claves entre las que Francia elige dónde van las unidades de un recurso (18.8, 20.7).
- **CORG-9**: el botón del Tratado de Barcelona (vía c) se desactiva si Francia no puede pagar de ninguna de las dos formas, y el formulario solo deja la forma que puede pagar. No deja elegir dos veces la misma carta.
- **CORG-10**: el formulario de tratos ofrece solo los niveles de influencia que se pueden ceder (potencia menor, sentido y cantidad), y milicias solo donde caben según los límites de Invierno y la reserva, con el máximo del turno. Un receptor en guerra solo aparece si el mismo trato puede traer la paz; si se envía sin ella, el servidor la sigue pidiendo.

Lecturas tomadas:
- CORE-1: 17.2 limita también a TM-061, aunque su texto solo pida control (la lectura del informe, ya aplicada a TM-096 y TM-101). En TM-113 cuentan los enemigos de Norte de África y los de los nazaríes.
- CORE-5: el paréntesis de TM-067 limita el asentamiento, no la caja (5.2, 17.4). Se aplica el mismo límite a TM-011, cuyo texto no lo menciona, porque 5.2 dice «never».

## F. Probabilidades de un combate y líder prestado

- **ODDS-3**: el panel ya no falla cuando los marcadores no permiten la retirada que probaba primero (5.3), ni con varios dueños que no pueden ir al mismo espacio (14.1). Prueba las respuestas legales en orden: cuantas unidades quepan dentro, luego menos; y cuenta la primera que la propia batalla acepta.
- **ODDS-A1**: un líder de la otra potencia del jugador, en paz en ese espacio, presta el mando y no la guerra. Mientras dura el combate manda como si fuera de la potencia de las unidades; las unidades de su potencia que ya estaban allí no tiran dados, no sufren bajas ni vuelven con la formación. El asedio se anota solo a nombre de la potencia en guerra y ya no se cierra al momento. Él puede dirigir después el asalto, y las ventanas de asalto lo ofrecen.
- **ODDS-1**: «Retreat to X» solo aparece si el vencido no tiene más que un espacio legal.
- **ODDS-2**: las líneas de unidades restantes ya no toman el dato de un resultado imposible (los dos bandos a cero): un bando eliminado queda en 0.
- **ODDS-4**: si un asalto fallido rompe el asedio propio pero sigue el de un aliado (15, 9.2), la fila lo dice y cuenta como desfavorable, igual que asediando solo.
- **ODDS-5**: dos finales más se anuncian como elección: el socorro con impactos iguales (dentro, se rompe el asedio; fuera, sigue) y la batalla ganada por un atacante sin retirada y con pocas unidades (el vencido dentro, el atacante es eliminado; fuera, hay asedio). La fila puntúa por lo que conviene a quien elige. En un socorro, la línea de la carga cuenta ya que la caballería se pierde primero, y coincide con las cifras de después, salvo un punto de redondeo.
- **ODDS-6**: un combate naval en un puerto asediado ya no lleva la nota de que cambia el asedio.
- **ODDS-7**: con *Surprise Attack* contra dos o más potencias, las bajas se reparten como en la batalla (9.2, 14 paso 8), con el dado de la impar. 3 regulares portugueses contra 1 milicia castellana y 1 regular aragonés: 60 %, no 56 %.
- **ODDS-8**: la ciudad francesa que Maximiliano gana en campo (20.7) se anuncia como sitiada y no como tomada.
- **ODDS-9**: mientras el defensor puede evitar la batalla o meterse dentro, el panel dice que eso no se cuenta.
- **ODDS-10**: ganar el asalto a Argel antes de *Algiers Regency* elimina a los de dentro y termina el asedio, pero no pone control (20.2). El panel y el diario lo dicen.

**Lecturas tomadas**

- El asalto ganado a la Argel independiente termina el asedio: no queda nadie a quien asaltar y así no se gasta otro asalto.
- Con *Surprise Attack* se supone que cada dueño del bando golpeado elige las bajas que mejor dejan al conjunto.

## G. La página: escritorio, teléfono, mala conexión y repetición

- **CORG-1**: «Pass» y «Pass ahead of time» salen apagados con el motivo que daría el servidor: carta natal, Bula papal o evento obligatorio en la mano, más cartas que el Admin (11.0), o los eventos cabecera sin acabar, también durante una batalla de uno de sus eventos. En el teléfono el motivo se lee junto al botón. Lo dice `GET /tm/waiting` solo a su jugador (`no_pass`), con la misma función que usa la negativa (`deck_engine.tm_no_pass`).
- **CORG-2, PAGEC-4**: el aviso «haz clic en uno de los lugares iluminados» ocupa la fila de las pestañas de los tableros en vez de tapar el mapa, y el mapa se ajusta para que los lugares encendidos queden a la vista. A pantalla completa, el aviso tiene la parte de arriba y el mapa el resto.
- **CORG-3**: terminada la partida, el aviso dice quién ganó y con qué victoria, junto a «Watch the replay». Ya no hay «Pass» ni «↩ Resume».
- **CORG-4**: la cabecera cabe a cualquier ancho desde 1101 píxeles. Donde no cabe en una fila, las cuatro potencias bajan a una segunda: el moderador hasta 1599 píxeles, los jugadores hasta 1279. ☰ queda siempre a la vista.
- **CORG-5**: aplicado o cerrado el evento, se cierra la elección de lugar abierta con «🗺 Map».
- **CORG-6**: durante el momento para cartas de respuesta, el jugador que espera ve el motivo, con el menú de acciones, «End impulse» y «Pass» cerrados. Antes de su impulso, el panel dice que aún no ha empezado. No se dice a quién se espera.
- **CORG-7**: a un jugador sujeto a las reglas solo se le encienden los destinos que dice el servidor. Si ahora no puede mover a ninguna parte, no se enciende nada y se da el motivo («Play a card first…»).
- **CORG-8**: al terminar el impulso, el movimiento abierto se suelta, las luces se apagan y la página deja de retener los cambios.
- **PAGEC-1**: si una orden se queda sin respuesta (red cortada, 502), la página dice que puede haberse hecho o no, nunca «Not done», suelta lo que se estaba eligiendo y relee la partida en el acto.
- **PAGEC-2**: una parte de la partida que no se pudo leer se vuelve a pedir sola, cada vez más espaciada, con «Try now». Una mano que no se pudo leer no se muestra como vacía.
- **PAGEC-3**: en la repetición de TM, lo que el moderador deshizo y rehízo se cuenta otra vez jugada a jugada.
- **PAGEC-5**: en el teléfono, la fila de las pestañas queda arriba del todo, sin hueco.
- **PAGEC-6**: en el teléfono, el botón de la repetición del impulso queda al pie del mapa aunque la mano estuviera abierta.
- **PAGEC-7**: en el escritorio, cerrar el panel del lugar abandona el movimiento y apaga sus destinos. En el teléfono, donde el panel tapa el mapa, el movimiento sigue con su aviso y sus destinos.
- **PAGEC-8**: las piezas de otros jugadores se ven sin «Move», «Dismount» ni espacio. El moderador las conserva todas.
- **PAGEC-9**: la sesión caducada se dice, con «Sign in», y se apaga la luz verde del canal en directo.

### Lecturas tomadas

- PAGEC-7: el hallazgo admitía apagar las luces o conservar el movimiento. Se hace lo primero en el escritorio y lo segundo en el teléfono.
- CORG-8: si el impulso se termina desde otro dispositivo con piezas elegidas en este, la página sigue avisando «The game has changed…»; al pulsar «Show the changes» el movimiento se suelta.
- CORG-2: a pantalla completa en el escritorio, con el mapa debajo de los paneles (la disposición «under» que elige el jugador), algún destino puede quedar bajo el panel lateral. La tecla P lo esconde.

### El mismo defecto en otros juegos (no tocado)

- IE: la repetición tampoco cuenta lo rehecho (`film._fold` se llama con `redo` solo en TM); en el teléfono, las pestañas `#ie-tabs` dejan el hueco de PAGEC-5 y el botón de la repetición el de PAGEC-6; la cabecera del moderador comparte las reglas de estilo que causaban CORG-4 (en IE no se ha medido).
- VQ, IE, PIP y CoS: una lectura fallida no se repite y la mano sale como «Hand is empty.». Además `refreshHand` (`castle-app.js`) pasa por el jugador cuando la lectura de la mano falla, porque la toma por vacía.

## H. Los textos

- **I18N-1**: las líneas del diario que se armaban con trozos son ahora frases enteras, con su traducción.
- **I18N-2**: los eventos preguntan «Declarar una guerra gratis» y ofrecen «España contra Norte de África». **I18N-3**: el formulario de una guerra exterior dice en frase aparte que faltan unidades. **I18N-4**: las dos negativas del servidor se traducen enteras.
- **I18N-5**: las notificaciones dicen nombres (Sixto IV, Carlos VIII) y no códigos; lo que no tiene frase no se envía.
- **I18N-6**: los tratados de Francia citan 20.7. **I18N-7** e **I18N-8**: textos y términos corregidos.
