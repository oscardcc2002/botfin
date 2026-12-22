# Botfin

Cartera virtual de 1.000 € en Bitcoin, Ethereum, Solana y dos ETF. Todas las operaciones son ficticias. El programa solo consulta datos de mercado públicos y puede enviar avisos al chat privado autorizado.

[**Ver cartera e informe**](RESUMEN.md) · [**Abrir Telegram**](https://t.me/Oscfinbot?start=prueba) · [**Probar Telegram**](https://github.com/oscardcc2002/botfin/actions/workflows/telegram.yml) · [**Últimas ejecuciones**](https://github.com/oscardcc2002/botfin/actions/workflows/bot.yml)

![Valor de la cartera, evolución y distribución](panel.svg)

## Consultar desde el móvil

Abre [@Oscfinbot](https://t.me/Oscfinbot?start=prueba), pulsa **Iniciar** y elige una opción del teclado. Telegram entrega cada pulsación al [sitio personal de Botfin](https://botfin-telegram.justperiwinkle64.chatgpt.site) a través de un webhook. El sitio responde con la última información guardada en GitHub. Las consultas son de solo lectura y cada botón se procesa al recibirlo.

Cada respuesta de Telegram se vincula al mensaje que la originó. También puedes escribir el nombre de un botón sin emoji, por ejemplo «Cartera» o «Estrategia». Escribe «Hola» para ver la ayuda. La hora dentro de cada informe indica cuándo se guardó la cartera. La hora de Telegram indica cuándo se envió el mensaje.

Si el informe muestra una hora antigua, comprueba el [panel](RESUMEN.md) y el estado de [Bot simulado](https://github.com/oscardcc2002/botfin/actions/workflows/bot.yml). Un mensaje puede llegar enseguida aunque los precios lleven tiempo sin actualizarse.

| Comando | Qué muestra |
|:--|:--|
| `/cartera` | Saldo, efectivo, posiciones y resultado desde cada compra |
| `/rendimiento` | Resultado diario y total, caídas, costes, ventas y referencias |
| `/mercados` | Precio en euros, proveedor y hora de cada cotización |
| `/estrategia` | Medias elegidas, diferencia entre ellas y tendencia por activo |
| `/evaluacion` | Ensayo histórico de la estrategia frente a comprar y mantener |
| `/operaciones` | Últimas seis operaciones y resultado neto de las ventas |
| `/estado` | Fuentes disponibles, protección y ventas pendientes |
| `/resumen` | Informe del día hasta el último ciclo |
| `/prueba` | Confirmación de que el bot puede responder |
| `/ayuda` | Lista de comandos |

**Para enviar una prueba sin actualizar la cartera**, abre [Probar Telegram](https://github.com/oscardcc2002/botfin/actions/workflows/telegram.yml) en GitHub y pulsa **Run workflow** en `main`. Para ejecutar el ciclo completo, abre [Bot simulado](https://github.com/oscardcc2002/botfin/actions/workflows/bot.yml) y pulsa **Run workflow**. El ciclo completo puede registrar nuevas operaciones ficticias.

## Frecuencia y avisos

- GitHub Actions programa el cálculo de la cartera en los minutos 07, 22, 37 y 52. Puede haber [retrasos o ejecuciones omitidas](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule). Las consultas de Telegram funcionan entre ciclos. El teléfono y el ordenador pueden estar apagados.
- El primer ciclo de cada día a partir de las **21:00 de Madrid** prepara un resumen. La variación de hoy se mide desde el último saldo registrado antes del cambio de día en Madrid. El informe de las 21 h es una foto hasta ese momento. Las criptomonedas siguen cotizando.
- Las compras, las ventas, la protección, los fallos de precios y la recuperación generan avisos. Un fallo continuo del mismo activo genera un aviso al empezar. En caso de fallo de Telegram, el próximo ciclo reintenta los mensajes pendientes, hasta cinco por ciclo.
- La cartera se guarda en Git antes de entregar los avisos. Una interrupción entre un envío aceptado y su registro podría repetir el mensaje. Si falla GitHub Actions por completo, el bot tampoco puede avisar. Comprueba siempre la hora del último informe.

## Estrategia

| Activo | Referencia en euros | Peso objetivo al entrar |
|:--|:--|--:|
| Bitcoin | BTCEUR | 10 % |
| Ethereum | ETHEUR | 10 % |
| Solana | SOLEUR | 10 % |
| S&P 500 | SXR8.DE | 35 % |
| MSCI World | EUNL.DE | 35 % |

Los dos fondos cotizados representan los índices en la simulación. El bot usa el precio del ETF en euros. Los pesos marcan el importe de cada entrada según el patrimonio disponible. No hay rebalanceo continuo, posiciones cortas, deuda ni apalancamiento.

1. El programa consulta [Binance](https://developers.binance.com/docs/binance-spot-api-docs/rest-api/market-data-endpoints) para cripto y Yahoo Finance para ETF y respaldo de cripto. Separa el precio de valoración de los cierres diarios usados para decidir.
2. En cada nueva sesión cerrada evalúa 16 combinaciones de medias móviles. Usa hasta 730 observaciones de ajuste y 180 de validación. Puntúa el rendimiento después de comisiones menos la mayor caída. Solo cambia de pareja si la ventaja de la nueva en validación supera dos puntos.
3. Si la media corta supera a la larga en más de un 0,50 %, la señal es alcista. Si cae más de un 0,50 % por debajo, es bajista. Dentro de la banda mantiene la posición anterior. La señal queda fija durante la sesión. La gestión del riesgo se comprueba en todos los ciclos.
4. Primero se actualizan las valoraciones, luego se estudian las salidas y por último las compras. Se simulan fracciones con una comisión del **0,15 % por lado**. Al comprar, la comisión sale del importe destinado a la compra. Al vender, se resta de lo recuperado.
5. Con una caída del **20 % desde el máximo registrado** se bloquean las compras y se simulan las ventas posibles en el mismo ciclo. Si un mercado está cerrado o no hay precio válido, la venta queda pendiente. La protección permanece activada. Los saltos de precio, los retrasos y los costes pueden llevar la pérdida por encima del umbral.

### Calidad de los datos

La antigüedad admitida es de 10 minutos en cripto y 25 minutos para una operación en ETF. El motor contrasta el [calendario ordinario de Xetra](https://www.cashmarket.deutsche-boerse.com/cash-en/trading/trading-calendar-and-trading-hours) con el horario publicado por el proveedor. Las sesiones extraordinarias pueden cambiar. Las criptomonedas usan cierres UTC.

Si faltan cierres recientes de un ETF, se consulta el cierre anterior publicado para la sesión siguiente y se contrasta con la última vela de cinco minutos. Una discrepancia superior al 1,5 % o la falta de confirmación bloquea ese activo. Ambos datos proceden de Yahoo Finance y pueden compartir errores.

Si faltan precios, se conserva la última valoración conocida y aparece **Datos parciales**. Cuando el activo afectado está en cartera también se bloquean las nuevas compras. El cálculo omite impuestos, diferencial de compraventa y deslizamiento. Las posiciones abiertas se valoran antes de una eventual comisión de salida.

## Cómo interpretar las cifras

- [Evolución diaria](evolucion.csv) guarda una fila por fecha de Madrid. La fila de hoy se actualiza en cada ciclo. El panel dibuja hasta 90 observaciones. Una fila parcial se identifica en la columna `datos_completos`.
- La comparación empieza en el primer ciclo con los cinco mercados disponibles para operar. Usa el saldo de ese momento y contrasta Botfin con una cesta fija según los pesos iniciales y con cada ETF por separado. Las referencias simulan una compra inicial con comisión y se mantienen sin rebalancear.
- [Historial](historial.csv) conserva los movimientos originales y añade unidades, importes, comisiones, motivo y resultado neto de las ventas nuevas. Los costes registrados comienzan en la versión 2. La base de una compra anterior se aproxima a partir de las unidades y el precio histórico redondeado. Un campo vacío indica que ese dato no se registró.

## Ensayo histórico

`/evaluacion` prueba **cada activo por separado** durante los últimos 180 intervalos entre cierres disponibles. Las fechas difieren entre criptomonedas y ETF. Se parte de efectivo y medias de 20 y 100 sesiones. Al inicio de cada bloque de 30 intervalos se seleccionan las medias con datos estrictamente anteriores al bloque. Cada decisión usa información anterior al cierre simulado de ejecución.

La estrategia y la alternativa de comprar y mantener pagan costes de entrada y salida. Se liquida cualquier posición al terminar el ensayo. La prueba aísla el efecto de las medias y omite la asignación conjunta y la protección global. La cartera en marcha se consulta con `/rendimiento`. Un buen resultado pasado no garantiza beneficios futuros.

## Configuración y privacidad

Los secretos del repositorio son `TELEGRAM_TOKEN` y `TELEGRAM_CHAT_ID`, en **Settings → Secrets and variables → Actions**. Si se ha compartido un token, revócalo en [@BotFather](https://t.me/BotFather) con `/revoke`, elige el bot y actualiza el secreto con el nuevo token. El chat debe ser privado y haber iniciado el bot. Los comandos no permiten comprar ni vender.

El repositorio es público. La información simulada, las plantillas de respuesta y los avisos pendientes son visibles. Mantén los datos de cuentas reales fuera del repositorio.

El sitio personal recibe las peticiones de Telegram y comprueba la clave de la petición y la identidad del chat. El código no guarda los mensajes entrantes. El token del bot sigue en los secretos de GitHub. El sitio lee `respuestas.json`, que contiene la hora, el menú, los informes y un verificador del chat calculado con una clave aleatoria independiente. El sitio [devuelve la respuesta a Telegram](https://core.telegram.org/bots/faq#how-can-i-make-requests-in-response-to-updates) en la misma petición. La página de acceso muestra solo un enlace al bot.

### Comprobar o restaurar la conexión

En [Conexión directa de Telegram](https://github.com/oscardcc2002/botfin/actions/workflows/conexion.yml), pulsa **Run workflow** en `main` y elige la acción.

- **comprobar** verifica la dirección registrada en Telegram sin enviar mensajes.
- **desconectar** conserva los mensajes pendientes y recupera la lectura en cada ciclo de la cartera. En ese modo, [Responder Telegram sin webhook](https://github.com/oscardcc2002/botfin/actions/workflows/consultas.yml) permite procesarlos manualmente.
- **activar** valida la dirección personal, comprueba las respuestas y conecta Telegram. Si ya hay otro destino registrado, se detiene. Para renovar la clave del webhook, desconecta y vuelve a activar.

Si restauras una copia antigua de la cartera, conserva el verificador vigente de `respuestas.json` o restablece la conexión. La lectura directa depende de que el sitio personal y la instantánea del repositorio continúen disponibles.

### Pruebas y recuperación

Se necesita Python 3.11 o posterior con datos de zonas horarias. No requiere paquetes de terceros.

- `python3 -B -m unittest discover -v` comprueba el motor, la persistencia, las cotizaciones y Telegram con datos aislados.
- [Verificar Botfin](https://github.com/oscardcc2002/botfin/actions/workflows/comprobar.yml) comprueba además las fuentes públicas sin modificar la cartera.
- `python3 -B bot.py ciclo` modifica la copia local de la cartera sin enviar mensajes. Usa una copia separada para ensayar cambios. `python3 -B bot.py avisos` utiliza los secretos del entorno y puede entregar mensajes.
- Si se interrumpe el guardado, recupera juntos los archivos de estado del último ciclo correcto desde el historial de Git. El programa se detiene ante un estado incompleto para evitar reiniciar el saldo por accidente.
