# Compresión de Datos e Imágenes: Apuntes y Algoritmos

Este documento recopila de forma estructurada y detallada la información de las diapositivas de la asignatura, enfocándose de manera estricta en el funcionamiento, lógica operativa, estructuras y ejemplos prácticos de los algoritmos de compresión, omitiendo el desarrollo de fórmulas matemáticas complejas.

---

## Tema 2: Codis de Huffman

El objetivo de los códigos de Huffman es minimizar la longitud media de la codificación de una fuente de información sin pérdidas. Se fundamenta en obtener códigos prefijo, donde ninguna palabra de código es prefijo de otra, garantizando una decodificación unívoca e instantánea.

### 1. Filosofía y Construcción del Algoritmo
El algoritmo opera de manera "bottom-up" (de abajo hacia arriba) construyendo un árbol binario a partir de las frecuencias o probabilidades de los símbolos:

1. **Ordenación:** Se listan todos los símbolos del alfabeto de la fuente ordenados de mayor a menor probabilidad o frecuencia de aparición.
2. **Fusión:** Se seleccionan los dos símbolos con menor probabilidad de la lista. Se fusionan en un nuevo nodo padre cuya probabilidad es la suma de las probabilidades de sus dos nodos hijos.
3. **Reducción:** Se elimina de la lista a los dos símbolos individuales y se introduce el nuevo nodo padre, manteniendo el orden decreciente de probabilidades en la lista.
4. **Recursión:** Se repiten los pasos 2 y 3 hasta que quede un único nodo raíz en la lista con una probabilidad acumulada de $1.0$ (o el número total de caracteres del archivo).
5. **Asignación de bits:** Partiendo de la raíz hacia las hojas, se asigna un bit `0` a cada rama que va en una dirección (por ejemplo, izquierda) y un bit `1` a la rama contraria (derecha). La palabra de código para cada símbolo es la secuencia de bits acumulada desde la raíz hasta su hoja correspondiente.

#### Propiedades Fundamentales
* **Optimización:** Los símbolos más frecuentes reciben códigos más cortos; los símbolos menos frecuentes reciben códigos más largos.
* **Longitud del código:** Los dos símbolos menos frecuentes acaban compartiendo el mismo nivel máximo en el árbol y sus códigos tienen exactamente la misma longitud, diferenciándose únicamente en el último bit.
* **No unicidad:** Los códigos de Huffman **no son únicos**. Dependiendo de cómo se rompan los empates entre frecuencias idénticas o de cómo se asignen los bits `0` y `1` a los lados del árbol, se obtendrán árboles diferentes. Todos ellos compartirán la misma longitud media mínima, pero pueden presentar varianzas distintas en las longitudes de sus palabras de código.

### 2. Variaciones y Extensiones

#### Códigos de Huffman No Binarios ($q$-arios)
Si el alfabeto del código utiliza un tamaño de base $q > 2$ (por ejemplo, ternario si $q=3$), el algoritmo fusiona los $q$ símbolos menos probables en cada paso en lugar de dos. 
* **Ajuste inicial:** Para garantizar que en el último paso queden exactamente $q$ elementos para fusionar en la raíz, puede ser necesario añadir símbolos ficticios (o *dummy*) con probabilidad $0$ en la primera iteración. El número de símbolos iniciales agrupados en el primer paso debe ser un entero $t$ ($2 \le t \le q$) que cumpla la congruencia matemática:
  $$t \equiv n \pmod{q-1}$$
  Donde $n$ es el número total de símbolos originales de la fuente.

#### Extensión $k$-ésima de la Fuente ($S^k$)
Consiste en agrupar los símbolos emitidos por la fuente en bloques de tamaño fijo $k$ antes de aplicar el algoritmo de Huffman estándar.
* **Lógica:** Al tratar los bloques como nuevos mega-símbolos, el algoritmo aprovecha la estructura combinatoria. Si la fuente es independiente (sin memoria), la extensión permite aproximar la longitud media de código por símbolo nativo directamente hacia el límite de la entropía teórica a medida que $k$ aumenta, diluyendo la ineficiencia que provoca la asignación obligatoria de un número entero de bits por cada decisión en el árbol.

#### Códigos Adaptativos (o Dinámicos)
Diseñados para escenarios donde no se conocen las estadísticas o frecuencias de la fuente de manera previa, o donde las estadísticas varían dinámicamente a lo largo del flujo de datos.

* **Esquema Semiadaptativo:** Consta de dos pasadas sobre los datos. En la primera pasada, cuenta todas las frecuencias del archivo y construye el árbol. En la segunda, codifica el archivo. Requiere obligatoriamente adjuntar una representación del árbol o la tabla de frecuencias en la cabecera del archivo comprimido para que el decodificador pueda interpretarlo, lo que penaliza el espacio en archivos pequeños.
* **Esquema Adaptativo Puro (Algoritmo Vitter / FGK):** El codificador y el decodificador empiezan con el mismo árbol vacío inicial y lo modifican simultáneamente en una sola pasada en tiempo real.
  * **Nodo ESC (Escape):** Es un nodo especial en el árbol con peso $0$. Cuando entra un carácter por primera vez en el flujo de datos, el codificador envía el código del nodo `ESC` seguido del carácter en texto claro (usando su código ASCII nativo de 8 bits). A partir de ese momento, el carácter se inserta en el árbol y se le asigna un peso inicial de $1$.
  * **Sibling Property (Propiedad de los hermanos):** Para que un árbol de Huffman sea óptimo, los nodos deben poder enumerarse de forma estrictamente creciente según sus pesos, de tal manera que los nodos hermanos aparezcan de forma adyacente en la lista. Cada vez que se procesa un carácter, se incrementa su peso y se comprueba si se viola esta propiedad; si es así, el nodo se intercambia de posición con el nodo de mayor número de orden que posea su mismo peso antiguo antes de realizar el incremento.

### 3. Códigos de Shannon-Fano
Es un método alternativo y anterior a Huffman que opera con un enfoque estrictamente top-down (de arriba hacia abajo):
1. Se ordenan los símbolos de forma decreciente según sus probabilidades.
2. Se divide la lista completa en dos subconjuntos contiguos de manera que la suma de las probabilidades de ambos subconjuntos sea lo más cercana y equilibrada posible.
3. Al primer subconjunto se le asigna el bit `0` y al segundo subconjunto el bit `1`.
4. El proceso se aplica de forma recursiva a cada uno de los subconjuntos por separado hasta que cada subconjunto contenga un único símbolo.

---

## Tema 4: Técnicas de Diccionario

Esta familia de algoritmos se basa en los trabajos publicados por Abraham Lempel y Jacob Ziv en 1977 y 1978. Su premisa fundamental es que las cadenas de caracteres tienden a repetirse dentro de un texto. En lugar de codificar caracteres individuales basándose en probabilidades, estos métodos construyen un almacén de cadenas (diccionario) y sustituyen las subsecuencias repetidas por indicadores estructurados compactos llamados **tokens**.

### 1. LZ77 (Algoritmo de Ventana Deslizante)
LZ77 no mantiene un diccionario estático en memoria, sino que utiliza el propio texto ya procesado como diccionario dinámico mediante una **ventana deslizante**.

#### Componentes de la Ventana
La ventana se desplaza continuamente sobre el texto y se compone de dos regiones contiguas de tamaño fijo:
* **Ventana de Búsqueda (Search Window):** Contiene la sección del texto que ya ha sido codificada recientemente (tamaño típico $S$). Funciona como el "diccionario".
* **Ventana Avanzada (Lookahead Buffer):** Contiene la secuencia de caracteres inmediatamentes siguientes que faltan por codificar (tamaño típico $L$).

#### Estructura del Token
Para codificar el contenido de la ventana avanzada, el algoritmo busca la coincidencia más larga que empiece dentro de la ventana de búsqueda. El resultado se emite en forma de una tripleta:
$$\text{Token} = [x, \lambda, d]$$
* **$d$ (Offset / Distancia):** Indica cuántos caracteres hacia atrás (hacia la izquierda), desde el inicio de la ventana avanzada, se encuentra el comienzo de la coincidencia en la ventana de búsqueda.
* **$\lambda$ (Match-Length / Longitud):** El número de caracteres consecutivos que coinciden de manera idéntica entre la ventana de búsqueda y la ventana avanzada.
* **$x$ (Literal):** El carácter real que se encuentra en la ventana avanzada justo después de la coincidencia procesada. Es indispensable para avanzar el flujo de compresión cuando no existen coincidencias previas (en cuyo caso se emite $[x, 0, 0]$).

### 2. LZSS (Lempel-Ziv-Storer-Szymanski)
LZSS es una optimización directa creada para mitigar el desperdicio de espacio que genera el formato rígido de tripleta de LZ77 cuando no hay coincidencias o cuando estas son extremadamente cortas (por ejemplo, de 1 solo carácter, donde un token ocupa más espacio que el propio carácter).

#### Lógica Operativa
Elimina el literal obligatorio del token de coincidencia e implementa un formato de salida binario flexible prefijado por un bit indicador (**Flag Bit**):
* **Flag `0`:** Indica que lo que sigue es un **Literal suelto**. Se transmite directamente el carácter original empleando su tamaño nativo (ej. 1 byte).
* **Flag `1`:** Indica que lo que sigue es un par de compresión estructurado: **`(match-length, offset)`**. Este par solo se genera si la longitud de la coincidencia supera un umbral mínimo predeterminado (típicamente $\ge 2$ o $3$ bytes), garantizando que la codificación del token sea siempre menor en tamaño que los caracteres que sustituye.

### 3. DEFLATE (Base de GZIP, ZIP y PNG)
DEFLATE es un sistema híbrido industrial de alto rendimiento que combina el poder de sustitución de cadenas de **LZSS** con la reducción estadística de **Huffman**.

#### Flujo de Trabajo
1. **Fase LZSS y Lazy Matching:** Los datos de entrada se analizan primero con el criterio de LZSS. Sin embargo, aplica una estrategia llamada *Lazy Matching* (coincidencia perezosa): si el algoritmo localiza una coincidencia de longitud $M$ en la posición actual, no la emite inmediatamente. En su lugar, evalúa la posición inmediatamente posterior; si en esa nueva posición encuentra una coincidencia más larga, descarta la primera oportunidad, emite la posición actual como un literal simple y aprovecha la coincidencia extendida en el siguiente paso.
2. **Fase de Bloques y Codificación de Entropía:** El flujo de salida se fracciona en bloques independientes. Cada bloque se somete a codificación de Huffman empleando dos alfabetos diferenciados con árboles dedicados:
   * **Alfabeto 1 (Literales y Longitudes):** Unifica los valores de los caracteres literales puros ($0-255$), un marcador de fin de bloque, y códigos que representan rangos de longitudes de coincidencia.
   * **Alfabeto 2 (Distancias):** Codifica los valores binarios correspondientes a los offsets o distancias de retroceso.
3. Los árboles de Huffman de estos alfabetos pueden ser fijos (estándar predefinido) o dinámicos (calculados y transmitidos de manera óptima para ese bloque específico).

### 4. LZ78
A diferencia de LZ77, LZ78 abandona la ventana deslizante limitada y construye un **diccionario explícito de frases** en memoria a medida que lee el texto.

#### Mecanismo de Codificación
* El diccionario empieza vacío (o con la frase nula en el índice 0).
* El algoritmo lee caracteres de la entrada hasta encontrar la secuencia de caracteres más larga posible que **ya exista** indexada en el diccionario. Supongamos que esta frase coincide con el índice $i$.
* Toma el siguiente carácter del flujo, denotado como $x$. Como la combinación de la frase en el índice $i$ seguida de $x$ ya no existe en el diccionario, el algoritmo realiza dos acciones:
  1. Emite el token: **`[i, x]`** (Índice de la base conocida, seguido del literal que rompe la coincidencia).
  2. Añade la nueva cadena combinada al diccionario asignándole el siguiente número de índice disponible.

### 5. LZW (Lempel-Ziv-Welch)
Es la optimización más extendida de LZ78. Su gran ventaja competitiva radica en que **elimina por completo los caracteres literales de los tokens transmitidos**, enviando única y exclusivamente cadenas de índices enteros.

#### Inicialización Obligatoria
Para poder eliminar el literal del token, LZW inicializa el diccionario de manera estricta rellenando las primeras entradas con todos los caracteres básicos individuales posibles del alfabeto nativo. En datos de tipo byte, las primeras 256 entradas ($0$ a $255$) se asignan automáticamente a los caracteres ASCII / Bytes directos.

#### Algoritmo de Codificación
* Se mantiene un acumulador de caracteres llamado cadena $P$ (Prefijo).
* Se lee el siguiente carácter del flujo, llamado $s$.
* Se evalúa si la combinación conjunta $P + s$ se encuentra guardada dentro del diccionario:
  * **SI existe:** Se actualiza el acumulador haciendo $P = P + s$, y se continúa leyendo el siguiente carácter sin emitir nada.
  * **NO existe:** 1. Se emite al flujo de salida el **índice numérico** correspondiente a la cadena $P$ (la cual está garantizado que sí existe en el diccionario).
    2. Se inserta la nueva combinación de caracteres $P + s$ en la siguiente posición libre del diccionario.
    3. Se vacía el acumulador reiniciándolo exclusivamente con el carácter sobrante: $P = s$.

---

## Tema 5: Otras Técnicas de Compresión

### 1. Transformación de Burrows-Wheeler (BWT)
BWT no reduce el volumen de los datos directamente, sino que realiza una **permutación reversible** del texto de entrada. Su propósito es reorganizar los caracteres de modo que las letras idénticas se agrupen de forma contigua si compartían contextos similares en el texto original.

#### Algoritmo de Codificación
1. **Matriz de Rotaciones:** Dada una cadena de texto original de longitud $N$, se generan todas sus $N$ permutaciones cíclicas rotando los caracteres uno a uno hacia la izquierda. Esto genera una matriz cuadrada de tamaño $N \times N$.
2. **Ordenación Lexicográfica:** Se ordenan todas las filas de la matriz de forma alfabética estricta (lexicográficamente).
3. **Generación de la Salida:** La transformación emite únicamente dos elementos:
   * La cadena formada por la lectura secuencial de la **última columna ($L$)** de la matriz ordenada.
   * El **número de índice de la fila** donde quedó alojada la cadena de texto original idéntica dentro de la matriz ordenada.

### 2. Move-to-Front (MtF)
Es un algoritmo de codificación de datos diseñado para procesar flujos de caracteres que presentan altas repeticiones locales (como la última columna de BWT), transformándolos en una secuencia de enteros fuertemente sesgada hacia el valor cero.

#### Lógica de Operación
* El algoritmo mantiene una lista dinámica indexada que contiene todos los caracteres posibles del alfabeto.
* Cuando se lee un carácter del mensaje de entrada:
  1. Se localiza la posición (índice) que ocupa actualmente dicho carácter dentro de la lista dinámica.
  2. Se emite ese número de **índice** a la salida.
  3. **Actualización:** Se extrae el carácter de su ubicación actual y se desplaza obligatoriamente hacia la **primera posición (Índice 0)** de la lista, empujando los demás elementos hacia atrás.

### 3. Códigos de Rice
Los códigos de Rice constituyen una variante altamente eficiente de la codificación Golomb, optimizada para hardware y bajo nivel debido a que restringe el uso de divisores exclusivamente a potencias de dos ($m = 2^k$).

#### Proceso de Codificación
Para codificar un valor entero positivo $x$ utilizando el parámetro de control $k$:
1. **Cálculo del Cociente ($q$):** Se obtiene mediante una división entera: $q = x // 2^k$.
2. **Codificación Unaria de $q$:** Se escribe el valor de $q$ utilizando formato unario (secuencia ininterrumpida de $q$ bits en estado `1`).
3. **Bit Separador:** Se inserta un bit de parada en estado `0`.
4. **Cálculo del Residuo ($r$):** Se extrae el resto de la división: $r = x \pmod{2^k}$.
5. **Codificación Binaria de $r$:** El residuo $r$ se escribe directamente en binario natural ocupando exactamente $k$ bits.

### 4. Prediction with Partial Match (PPM)
PPM es uno de los modelos de compresión estadística basados en contexto más potentes en el ámbito sin pérdidas.

#### Lógica del Modelo de Contextos
* El "contexto de orden $N$" representa la cadena exacta formada por los $N$ caracteres que preceden inmediatamente al símbolo actual. El sistema mantiene tablas estadísticas dinámicas donde registra cuántas veces ha aparecido cada letra del alfabeto después de cada contexto conocido.
* El algoritmo intenta predecir el símbolo entrante empleando el contexto más largo disponible (el orden máximo configurado).
* **Mecanismo de Escape (ESC):** Si el carácter que se acaba de leer nunca ha aparecido previamente bajo el contexto actual de orden $N$, el algoritmo activa un procedimiento de seguridad:
  1. Emite un carácter especial de **Escape (ESC)**.
  2. Baja el nivel de análisis degradándolo al contexto inmediatamente inferior de orden $N-1$.
  3. Intenta codificar el carácter en la tabla del nuevo orden. Si tampoco se registra allí, repite el proceso bajando peldaños secuencialmente.
