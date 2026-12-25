using System.Net.Http.Headers;
using System.Text;
using System.Text.Encodings.Web;
using System.Text.Json;
using System.Text.Json.Nodes;

// Servidor MCP (stdio) que repassa as chamadas ao add-in dentro do Revit (http://localhost:48884).
// O Claude Desktop inicia este processo; stdout é exclusivo do protocolo, logs vão para stderr.

var port = Environment.GetEnvironmentVariable("REVIT_MCP_PORT") ?? "48884";
var http = new HttpClient { BaseAddress = new Uri($"http://localhost:{port}/"), Timeout = TimeSpan.FromSeconds(150) };
var jsonOpts = new JsonSerializerOptions { Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping };

Console.InputEncoding = new UTF8Encoding(false);
var stdout = new StreamWriter(Console.OpenStandardOutput(), new UTF8Encoding(false)) { AutoFlush = true };
var stdin = new StreamReader(Console.OpenStandardInput(), new UTF8Encoding(false));
var writeLock = new SemaphoreSlim(1, 1);

async Task Send(JsonNode msg)
{
    await writeLock.WaitAsync();
    try { await stdout.WriteLineAsync(msg.ToJsonString(jsonOpts)); }
    finally { writeLock.Release(); }
}

JsonNode Ok(JsonNode id, JsonNode result) => new JsonObject { ["jsonrpc"] = "2.0", ["id"] = id?.DeepClone(), ["result"] = result };
JsonNode Err(JsonNode id, int code, string message) => new JsonObject
{
    ["jsonrpc"] = "2.0", ["id"] = id?.DeepClone(),
    ["error"] = new JsonObject { ["code"] = code, ["message"] = message }
};

JsonNode ToolResult(string text, bool isError) => new JsonObject
{
    ["content"] = new JsonArray(new JsonObject { ["type"] = "text", ["text"] = text }),
    ["isError"] = isError
};

async Task<JsonNode> CallRevit(string tool, JsonNode args)
{
    var body = new JsonObject { ["tool"] = tool, ["args"] = args?.DeepClone() ?? new JsonObject() };
    var content = new StringContent(body.ToJsonString(jsonOpts), Encoding.UTF8);
    content.Headers.ContentType = new MediaTypeHeaderValue("application/json");
    try
    {
        HttpResponseMessage resp;
        if (tool == "revit_status")
            resp = await http.GetAsync("status");
        else if (tool == "job_status")
        {
            var jid = Uri.EscapeDataString(args?["job_id"]?.ToString() ?? "");
            bool cancel = args?["cancel"]?.GetValueKind() == JsonValueKind.True;
            resp = await http.GetAsync($"job?id={jid}" + (cancel ? "&cancel=1" : ""));
        }
        else
            resp = await http.PostAsync("call", content);
        var text = await resp.Content.ReadAsStringAsync();
        var node = JsonNode.Parse(text);
        bool ok = node?["ok"]?.GetValue<bool>() ?? false;
        return ok
            ? ToolResult(node["result"]?.ToJsonString(jsonOpts) ?? "null", false)
            : ToolResult("Erro no Revit: " + (node?["error"]?.ToString() ?? text), true);
    }
    catch (HttpRequestException)
    {
        return ToolResult("Não consegui falar com o Revit. Verifique se o Revit 2025 está aberto, com um modelo carregado, e se o add-in 'Revit MCP' foi liberado na inicialização.", true);
    }
    catch (TaskCanceledException)
    {
        return ToolResult("O Revit demorou demais para responder (timeout).", true);
    }
}

var tools = JsonNode.Parse(ToolCatalog.Json).AsArray();
foreach (var t in JsonNode.Parse(ToolCatalog2.Json).AsArray()) tools.Add(t.DeepClone());
foreach (var t in JsonNode.Parse(ToolCatalog3.Json).AsArray()) tools.Add(t.DeepClone());

string line;
while ((line = await stdin.ReadLineAsync()) != null)
{
    if (string.IsNullOrWhiteSpace(line)) continue;
    JsonNode msg;
    try { msg = JsonNode.Parse(line); }
    catch { await Send(Err(null, -32700, "Parse error")); continue; }

    var id = msg?["id"];
    var method = msg?["method"]?.GetValue<string>();
    if (method == null) continue;                 // resposta de cliente: ignorar
    bool isNotification = id == null;

    try
    {
        switch (method)
        {
            case "initialize":
                var requested = msg["params"]?["protocolVersion"]?.GetValue<string>() ?? "2025-06-18";
                await Send(Ok(id, new JsonObject
                {
                    ["protocolVersion"] = requested,
                    ["capabilities"] = new JsonObject { ["tools"] = new JsonObject { ["listChanged"] = false } },
                    ["serverInfo"] = new JsonObject { ["name"] = "revit-mcp", ["version"] = "0.5.0" },
                    ["instructions"] = "Ferramentas para ler e editar o modelo aberto no Revit 2025. Coordenadas e distâncias em METROS, ângulos em GRAUS. Alterações entram como transações nomeadas 'Claude MCP: ...' e podem ser desfeitas com Ctrl+Z no Revit. Antes de qualquer alteração ou exportação, explique o plano ao usuário, rode com dry_run=true quando existir e espere o OK dele. Se uma chamada voltar pending=true, use job_status; se der timeout, use revit_status para ver se há diálogo aberto."
                }));
                break;

            case "ping":
                await Send(Ok(id, new JsonObject()));
                break;

            case "tools/list":
                await Send(Ok(id, new JsonObject { ["tools"] = tools.DeepClone() }));
                break;

            case "tools/call":
                var name = msg["params"]?["name"]?.GetValue<string>();
                var toolArgs = msg["params"]?["arguments"];
                // chamadas em paralelo são serializadas pelo Revit de qualquer jeito
                var result = await CallRevit(name, toolArgs);
                await Send(Ok(id, result));
                break;

            default:
                if (!isNotification) await Send(Err(id, -32601, $"Método não suportado: {method}"));
                break;
        }
    }
    catch (Exception ex)
    {
        Console.Error.WriteLine(ex);
        if (!isNotification) await Send(Err(id, -32603, ex.Message));
    }
}

static class ToolCatalog
{
    public const string Json = """
[
 {"name":"get_model_info","description":"Informações do modelo aberto no Revit: título, caminho, vista ativa, dados do projeto.","inputSchema":{"type":"object","properties":{}}},
 {"name":"get_selection","description":"Lista os elementos atualmente selecionados no Revit (id, nome, categoria, família, tipo, nível).","inputSchema":{"type":"object","properties":{}}},
 {"name":"list_categories","description":"Lista as categorias do modelo (nome como aparece no Revit e o BuiltInCategory OST_...).","inputSchema":{"type":"object","properties":{}}},
 {"name":"list_elements","description":"Lista elementos de uma categoria. Aceita o nome da categoria como aparece no Revit (ex.: 'Paredes') ou o BuiltInCategory (ex.: 'OST_Walls').","inputSchema":{"type":"object","properties":{"category":{"type":"string"},"limit":{"type":"integer","default":200},"active_view_only":{"type":"boolean","default":false}},"required":["category"]}},
 {"name":"get_parameters","description":"Lê todos os parâmetros de um elemento (e opcionalmente do tipo).","inputSchema":{"type":"object","properties":{"element_id":{"type":"integer"},"include_type":{"type":"boolean","default":false}},"required":["element_id"]}},
 {"name":"set_parameter","description":"Altera o valor de um parâmetro. Valores numéricos são interpretados nas unidades do projeto (ex.: '1.20' ou '120 cm'). Use on_type=true para alterar o parâmetro de tipo. Se houver parâmetros com o mesmo nome (ex.: 'Espaçamento' em paredes cortina), passe 'builtin' com o nome BuiltInParameter mostrado em get_parameters.","inputSchema":{"type":"object","properties":{"element_id":{"type":"integer"},"parameter":{"type":"string"},"builtin":{"type":"string"},"value":{"type":"string"},"on_type":{"type":"boolean","default":false}},"required":["element_id","value"]}},
 {"name":"select_elements","description":"Seleciona elementos no Revit e (opcionalmente) dá zoom neles.","inputSchema":{"type":"object","properties":{"element_ids":{"type":"array","items":{"type":"integer"}},"zoom":{"type":"boolean","default":true}},"required":["element_ids"]}},
 {"name":"list_levels","description":"Lista os níveis com elevação em metros.","inputSchema":{"type":"object","properties":{}}},
 {"name":"list_views","description":"Lista as vistas (sem templates). Filtro opcional por tipo: FloorPlan, CeilingPlan, Section, Elevation, ThreeD, Schedule, DrawingSheet...","inputSchema":{"type":"object","properties":{"view_type":{"type":"string"}}}},
 {"name":"get_bounding_box","description":"Caixa envolvente de um elemento em metros (mín, máx e dimensões). Útil para posicionar elementos em relação a outro (ex.: uma escada).","inputSchema":{"type":"object","properties":{"element_id":{"type":"integer"}},"required":["element_id"]}},
 {"name":"list_family_types","description":"Lista tipos de família carregados (type_id, família, tipo). Filtro opcional por categoria.","inputSchema":{"type":"object","properties":{"category":{"type":"string"}}}},
 {"name":"place_family_instances","description":"Insere várias instâncias de um tipo de família de uma vez, numa única transação. Pontos em metros; rotação em graus em torno do eixo Z. Só funciona com famílias não hospedadas.","inputSchema":{"type":"object","properties":{"type_id":{"type":"integer"},"level_id":{"type":"integer"},"points":{"type":"array","items":{"type":"object","properties":{"x":{"type":"number"},"y":{"type":"number"},"z":{"type":"number"},"rotation_deg":{"type":"number"}},"required":["x","y"]}}},"required":["type_id","points"]}},
 {"name":"move_elements","description":"Move elementos por um vetor (dx, dy, dz) em metros.","inputSchema":{"type":"object","properties":{"element_ids":{"type":"array","items":{"type":"integer"}},"dx":{"type":"number"},"dy":{"type":"number"},"dz":{"type":"number"}},"required":["element_ids"]}},
 {"name":"duplicate_type","description":"Duplica um tipo (de família ou de sistema, ex.: tipo de parede cortina) com um novo nome. source_id pode ser o id do tipo ou de um elemento daquele tipo. Retorna o id do novo tipo.","inputSchema":{"type":"object","properties":{"source_id":{"type":"integer"},"new_name":{"type":"string"}},"required":["source_id","new_name"]}},
 {"name":"change_type","description":"Troca o tipo de um ou mais elementos.","inputSchema":{"type":"object","properties":{"element_ids":{"type":"array","items":{"type":"integer"}},"type_id":{"type":"integer"}},"required":["element_ids","type_id"]}},
 {"name":"copy_elements","description":"Copia elementos deslocando por (dx, dy, dz) em metros. Retorna os ids das cópias.","inputSchema":{"type":"object","properties":{"element_ids":{"type":"array","items":{"type":"integer"}},"dx":{"type":"number"},"dy":{"type":"number"},"dz":{"type":"number"}},"required":["element_ids"]}},
 {"name":"get_location","description":"Geometria de localização de elementos: início/fim de linhas (linhas de detalhe, paredes, vigas) ou ponto + rotação de famílias. Metros.","inputSchema":{"type":"object","properties":{"element_ids":{"type":"array","items":{"type":"integer"}}},"required":["element_ids"]}},
 {"name":"get_stair_runs","description":"Lê uma escada por componente lance a lance: tipo, níveis, espelho/piso reais, e para cada lance o caminho (início/fim), largura, nº de espelhos, elevações e contorno; e os patamares com contorno. element_id pode ser a escada, um lance ou um patamar. Metros.","inputSchema":{"type":"object","properties":{"element_id":{"type":"integer"}},"required":["element_id"]}},
 {"name":"create_stair","description":"Cria uma escada por componente (lances retos + patamares). Altura = diferença entre os níveis; espelho = altura/risers. Cada lance: start [x,y] + direction [dx,dy] (sentido de subida) ou end [x,y]; risers do lance; width; justification left|center|right. Sem 'end', o comprimento do lance = (risers-1)*tread. A soma dos risers dos lances deve ser igual a 'risers'. landings: 'auto' (padrão, patamar automático entre lances consecutivos) ou lista [{after_run:N, points:[[x,y],...]}]. Use dry_run=true para só calcular e conferir antes de criar. Sempre peça confirmação do usuário antes de criar.","inputSchema":{"type":"object","properties":{"base_level_id":{"type":"integer"},"top_level_id":{"type":"integer"},"type_id":{"type":"integer"},"like_stair_id":{"type":"integer","description":"Usa o mesmo tipo desta escada existente"},"risers":{"type":"integer"},"tread":{"type":"number"},"runs":{"type":"array","items":{"type":"object","properties":{"start":{"type":"array","items":{"type":"number"}},"end":{"type":"array","items":{"type":"number"}},"direction":{"type":"array","items":{"type":"number"}},"length":{"type":"number"},"risers":{"type":"integer"},"width":{"type":"number"},"justification":{"type":"string"}},"required":["start","risers"]}},"landings":{},"dry_run":{"type":"boolean","default":false}},"required":["base_level_id","top_level_id","risers","tread","runs"]}},
 {"name":"create_winder_stair","description":"Cria uma escada em LEQUE (L = virada de 90°, U = virada de 180°) como um único lance por esboço. Sistema local: origin [x,y] = canto EXTERNO do início do 1º lance (lado oposto à virada); direction [dx,dy] = sentido de subida do 1º lance; turn left|right = lado para onde a escada vira. straight_1 / winders / straight_2 = nº de PISOS no 1º trecho reto, no leque e no 2º trecho reto. tread = piso dos degraus retos; width = largura de cada lance; gap = vão entre os lances do U (0 = sem vão); winder_depth = profundidade do bloco do leque no U (padrão = width). Os espelhos do leque saem do ponto de giro (lado interno) com ângulos iguais. Nº de espelhos = pisos + 1. Use dry_run=true para conferir contorno, espelho e Blondel antes de criar. Sempre peça confirmação do usuário antes de criar.","inputSchema":{"type":"object","properties":{"base_level_id":{"type":"integer"},"top_level_id":{"type":"integer"},"shape":{"type":"string","enum":["U","L"],"default":"U"},"turn":{"type":"string","enum":["left","right"],"default":"left"},"origin":{"type":"array","items":{"type":"number"}},"direction":{"type":"array","items":{"type":"number"}},"width":{"type":"number"},"tread":{"type":"number"},"straight_1":{"type":"integer"},"winders":{"type":"integer"},"straight_2":{"type":"integer"},"gap":{"type":"number","default":0},"winder_depth":{"type":"number"},"type_id":{"type":"integer"},"like_stair_id":{"type":"integer"},"dry_run":{"type":"boolean","default":false}},"required":["base_level_id","top_level_id","origin","direction","width","tread","straight_1","winders","straight_2"]}},
 {"name":"delete_elements","description":"Exclui elementos (desfazível com Ctrl+Z no Revit). Confirme com o usuário antes de excluir.","inputSchema":{"type":"object","properties":{"element_ids":{"type":"array","items":{"type":"integer"}}},"required":["element_ids"]}},
 {"name":"family_list_templates","description":"Lista os templates de família (.rft) instalados. Filtro opcional por parte do nome (ex.: 'janela', 'window').","inputSchema":{"type":"object","properties":{"filter":{"type":"string"}}}},
 {"name":"family_new","description":"Cria uma família nova a partir de um template (.rft) e a mantém aberta em segundo plano. Retorna a chave 'doc' e as informações do template (planos de referência, parede hospedeira, parâmetros, subcategorias, elementos).","inputSchema":{"type":"object","properties":{"template":{"type":"string","description":"Nome (ex.: 'Janela métrica') ou caminho do .rft"},"name":{"type":"string","description":"Chave/nome da família"},"type_name":{"type":"string"}},"required":["template"]}},
 {"name":"family_open","description":"Abre um .rfa existente em segundo plano para edição.","inputSchema":{"type":"object","properties":{"path":{"type":"string"},"name":{"type":"string"}},"required":["path"]}},
 {"name":"family_list_docs","description":"Lista os documentos de família abertos (chaves).","inputSchema":{"type":"object","properties":{}}},
 {"name":"family_info","description":"Informações de uma família aberta: categoria, subcategorias, tipos, parâmetros (valores em metros/graus), planos de referência, níveis, parede hospedeira (espessura e direção exterior), geometria existente com caixa envolvente e vistas.","inputSchema":{"type":"object","properties":{"doc":{"type":"string","description":"Chave do documento de família (retornada por family_new/family_open)."}},"required":["doc"]}},
 {"name":"family_add_parameter","description":"Cria um parâmetro de família (ou reutiliza se já existir) e define valor ou fórmula. kind: length, angle, number, integer, yesno, text, material, area, volume. Comprimentos em metros, ângulos em graus, material pelo nome.","inputSchema":{"type":"object","properties":{"doc":{"type":"string","description":"Chave do documento de família (retornada por family_new/family_open)."},"name":{"type":"string"},"kind":{"type":"string"},"instance":{"type":"boolean","default":false},"group":{"type":"string","description":"dimensoes, materiais, restricoes, identidade, texto, graficos, construcao, dados"},"value":{},"formula":{"type":"string"}},"required":["doc","name"]}},
 {"name":"family_set_parameter","description":"Altera valor ou fórmula de um parâmetro da família no tipo atual (ou em type_name, criando o tipo se não existir).","inputSchema":{"type":"object","properties":{"doc":{"type":"string","description":"Chave do documento de família (retornada por family_new/family_open)."},"name":{"type":"string"},"value":{},"formula":{"type":"string"},"type_name":{"type":"string"}},"required":["doc","name"]}},
 {"name":"family_add_extrusion","description":"Cria uma extrusão sólida ou vazia na família. loops = lista de contornos fechados (o primeiro externo; os demais viram furos). start/end = deslocamentos em metros ao longo da normal do plano. Opções: material (nome), material_param (cria/associa parâmetro de material), subcategory (cria se não existir), cut_host para vazios.","inputSchema":{"type":"object","properties":{"doc":{"type":"string","description":"Chave do documento de família (retornada por family_new/family_open)."},"plane":{"type":"object","description":"Plano de esboço. origin [x,y,z] em metros; normal [x,y,z] (direção da extrusão); x_dir opcional.","properties":{"origin":{"type":"array","items":{"type":"number"},"description":"[x, y, z] em metros"},"normal":{"type":"array","items":{"type":"number"}},"x_dir":{"type":"array","items":{"type":"number"}}},"required":["normal"]},"loops":{"type":"array","items":{"type":"array","items":{"type":"object","description":"Segmento de contorno: {type:\"line\",start,end} | {type:\"arc\",start,mid,end} | {type:\"circle\",center,radius} | {type:\"rectangle\",center,width,height}. Pontos em coordenadas do modelo (metros), sobre o plano.","properties":{"type":{"type":"string","enum":["line","arc","circle","rectangle"]},"start":{"type":"array","items":{"type":"number"},"description":"[x, y, z] em metros"},"mid":{"type":"array","items":{"type":"number"},"description":"[x, y, z] em metros"},"end":{"type":"array","items":{"type":"number"},"description":"[x, y, z] em metros"},"center":{"type":"array","items":{"type":"number"},"description":"[x, y, z] em metros"},"radius":{"type":"number"},"width":{"type":"number"},"height":{"type":"number"}},"required":["type"]}}},"start":{"type":"number","default":0},"end":{"type":"number"},"solid":{"type":"boolean","default":true},"material":{"type":"string"},"material_param":{"type":"string"},"subcategory":{"type":"string"},"name":{"type":"string"},"cut_host":{"type":"boolean","default":true}},"required":["doc","plane","loops","end"]}},
 {"name":"family_add_symbolic_lines","description":"Cria linhas simbólicas (aparecem só nas vistas paralelas ao plano), ex.: indicação de abertura de esquadria em elevação. Subcategoria opcional.","inputSchema":{"type":"object","properties":{"doc":{"type":"string","description":"Chave do documento de família (retornada por family_new/family_open)."},"plane":{"type":"object","description":"Plano de esboço. origin [x,y,z] em metros; normal [x,y,z] (direção da extrusão); x_dir opcional.","properties":{"origin":{"type":"array","items":{"type":"number"},"description":"[x, y, z] em metros"},"normal":{"type":"array","items":{"type":"number"}},"x_dir":{"type":"array","items":{"type":"number"}}},"required":["normal"]},"segments":{"type":"array","items":{"type":"object","description":"Segmento de contorno: {type:\"line\",start,end} | {type:\"arc\",start,mid,end} | {type:\"circle\",center,radius} | {type:\"rectangle\",center,width,height}. Pontos em coordenadas do modelo (metros), sobre o plano.","properties":{"type":{"type":"string","enum":["line","arc","circle","rectangle"]},"start":{"type":"array","items":{"type":"number"},"description":"[x, y, z] em metros"},"mid":{"type":"array","items":{"type":"number"},"description":"[x, y, z] em metros"},"end":{"type":"array","items":{"type":"number"},"description":"[x, y, z] em metros"},"center":{"type":"array","items":{"type":"number"},"description":"[x, y, z] em metros"},"radius":{"type":"number"},"width":{"type":"number"},"height":{"type":"number"}},"required":["type"]}},"subcategory":{"type":"string"}},"required":["doc","plane","segments"]}},
 {"name":"family_delete_elements","description":"Exclui elementos dentro de uma família aberta (ex.: a abertura retangular padrão do template).","inputSchema":{"type":"object","properties":{"doc":{"type":"string","description":"Chave do documento de família (retornada por family_new/family_open)."},"element_ids":{"type":"array","items":{"type":"integer"}}},"required":["doc","element_ids"]}},
 {"name":"family_save","description":"Salva a família como .rfa (caminho do Windows, aceita %USERPROFILE%). close=true fecha depois de salvar.","inputSchema":{"type":"object","properties":{"doc":{"type":"string","description":"Chave do documento de família (retornada por family_new/family_open)."},"path":{"type":"string"},"overwrite":{"type":"boolean","default":true},"close":{"type":"boolean","default":false}},"required":["doc"]}},
 {"name":"family_close","description":"Fecha uma família aberta em segundo plano (save=false descarta alterações não salvas).","inputSchema":{"type":"object","properties":{"doc":{"type":"string","description":"Chave do documento de família (retornada por family_new/family_open)."},"save":{"type":"boolean","default":false}},"required":["doc"]}},
 {"name":"family_load_into_project","description":"Carrega uma família (aberta via doc ou um .rfa via path) no projeto ativo, sobrescrevendo se já existir. Retorna os type_id.","inputSchema":{"type":"object","properties":{"doc":{"type":"string","description":"Chave do documento de família (retornada por family_new/family_open)."},"path":{"type":"string"}}}},
 {"name":"family_add_opening","description":"Cria uma ABERTURA (elemento Opening) no hospedeiro da família (parede/piso/forro) com contorno livre: círculo, arcos, linhas. Diferente do vazio, a abertura corta também as paredes unidas ao hospedeiro (revestimentos/parede cebola). Contorno no plano da parede.","inputSchema":{"type":"object","properties":{"doc":{"type":"string","description":"Chave do documento de família (retornada por family_new/family_open)."},"plane":{"type":"object","description":"Plano de esboço. origin [x,y,z] em metros; normal [x,y,z] (direção da extrusão); x_dir opcional.","properties":{"origin":{"type":"array","items":{"type":"number"},"description":"[x, y, z] em metros"},"normal":{"type":"array","items":{"type":"number"}},"x_dir":{"type":"array","items":{"type":"number"}}},"required":["normal"]},"segments":{"type":"array","items":{"type":"object","description":"Segmento de contorno: {type:\"line\",start,end} | {type:\"arc\",start,mid,end} | {type:\"circle\",center,radius} | {type:\"rectangle\",center,width,height}. Pontos em coordenadas do modelo (metros), sobre o plano.","properties":{"type":{"type":"string","enum":["line","arc","circle","rectangle"]},"start":{"type":"array","items":{"type":"number"},"description":"[x, y, z] em metros"},"mid":{"type":"array","items":{"type":"number"},"description":"[x, y, z] em metros"},"end":{"type":"array","items":{"type":"number"},"description":"[x, y, z] em metros"},"center":{"type":"array","items":{"type":"number"},"description":"[x, y, z] em metros"},"radius":{"type":"number"},"width":{"type":"number"},"height":{"type":"number"}},"required":["type"]}},"perpendicular":{"type":"boolean","default":true}},"required":["doc","plane","segments"]}},
 {"name":"family_cut_geometry","description":"Cortar geometria (SolidSolidCutUtils): cutting_id (vazio ou sólido) corta cut_id. Use 'host' para o hospedeiro do template.","inputSchema":{"type":"object","properties":{"doc":{"type":"string","description":"Chave do documento de família (retornada por family_new/family_open)."},"cut_id":{"type":"string"},"cutting_id":{"type":"string"}},"required":["doc","cut_id","cutting_id"]}}
]
""";
}
