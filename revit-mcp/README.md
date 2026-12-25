# Revit MCP

- **O que faz:** liga o Claude ao Revit. O Claude consegue ler o modelo, editar elementos, criar famílias, escadas, folhas e vistas, exportar e rodar código C# dentro do Revit.
- **Onde roda:** add-in C# no Revit + servidor MCP rodando no `dotnet`, chamado pelo app do Claude.
- **Versão do Revit testada:** 2025 (.NET 8).
- **Versão:** 0.5 (folhas, vistas, viewports e etiquetas).

## Como funciona

```
App do Claude  ──stdio (MCP)──►  RevitMcp.Server.dll  ──HTTP localhost:48884──►  RevitMcp.Addin.dll (dentro do Revit)
```

- **`src/Addin`** — o add-in. Abre um `HttpListener` na porta **48884** quando o Revit inicia e executa os pedidos na thread do Revit. Cada grupo de ferramentas fica num arquivo (`ModelTools`, `FamilyTools`, `SheetTools`, `StairTools`, `WinderTools`, `DocTools`, `ScriptTools`).
- **`src/Server`** — o servidor MCP. Lê JSON-RPC do stdin e repassa pro add-in por HTTP. O catálogo das ferramentas (nome, descrição, parâmetros) fica em `Program.cs`, `ToolCatalog2.cs` e `ToolCatalog3.cs`. A porta pode ser trocada com a variável `REVIT_MCP_PORT`.
- **`src/Scripting`** — compilador C# (Roslyn) da ferramenta `executar_codigo`. Usa as DLLs do Roslyn que já vêm no .NET SDK.

## Ferramentas (61)

| Grupo | Ferramentas |
|---|---|
| Leitura | `get_model_info`, `get_selection`, `list_categories`, `list_elements`, `find_elements`, `get_parameters`, `get_location`, `get_bounding_box`, `list_levels`, `list_family_types`, `group_info`, `quantitativo`, `read_schedule`, `audit_model`, `revit_status`, `job_status`, `doc_resources` |
| Edição | `select_elements`, `set_parameter`, `set_parameter_bulk`, `change_type`, `duplicate_type`, `move_elements`, `copy_elements`, `copy_from_document`, `delete_elements`, `place_family_instances`, `tag_elements`, `load_family_file` |
| Famílias | `family_new`, `family_open`, `family_info`, `family_list_docs`, `family_list_templates`, `family_add_extrusion`, `family_add_opening`, `family_add_parameter`, `family_add_symbolic_lines`, `family_cut_geometry`, `family_delete_elements`, `family_set_parameter`, `family_save`, `family_close`, `family_load_into_project` |
| Escadas | `create_stair`, `create_winder_stair`, `get_stair_runs` |
| Folhas e vistas | `list_sheets`, `list_views`, `create_sheets`, `create_views`, `set_views`, `place_views`, `set_viewports`, `sheet_layout`, `set_sheet_params` |
| Exportação | `export_pdf`, `export_dwg`, `export_ifc`, `list_export_setups` |
| Script | `executar_codigo` |

## Como compilar e instalar

1. Instalar o .NET SDK 8 (e o 10, pro servidor): `winget install Microsoft.DotNet.SDK.8` e `winget install Microsoft.DotNet.SDK.10`.
2. Criar a pasta `_ref` aqui e copiar pra ela o `RevitAPI.dll` e o `RevitAPIUI.dll` de `C:\Program Files\Autodesk\Revit 2025\`. Elas não vão pro repo porque são da Autodesk.
3. No PC com Revit no .NET 8 (Revit 2025), criar `src\local.props` com:
   ```xml
   <Project><PropertyGroup><RevitTfm>net8.0</RevitTfm></PropertyGroup></Project>
   ```
   Sem esse arquivo, compila tudo em .NET 10.
4. Na 1ª instalação: copiar o `RevitMcp.addin` pra `%APPDATA%\Autodesk\Revit\Addins\2025\` e criar a pasta `RevitMcp` do lado.
5. Fechar o Revit e rodar o **`atualizar.bat`**. Ele compila os 3 projetos, copia o add-in pro Revit e o servidor pra pasta `server\`.
6. Registrar o servidor no app do Claude (só na 1ª vez), apontando pro `server\RevitMcp.Server.dll`. Exemplo:
   ```json
   "revit": {
     "command": "dotnet",
     "args": ["C:\\Users\\SEU_USUARIO\\Documents\\RevitMCP\\server\\RevitMcp.Server.dll"]
   }
   ```
7. Fechar e abrir o app do Claude e abrir o Revit.

> O `atualizar.bat` espera achar o add-in já instalado em `%APPDATA%\Autodesk\Revit\Addins\2025\RevitMcp\RevitMcp.Addin.dll`. Na 1ª vez, compila e copia a DLL na mão antes (passo 4).

## Segurança

- O add-in só escuta em `localhost`, então outro computador da rede não chega nele.
- Pedido vindo de página da internet é recusado (`src/Addin/RequestGuard.cs`): nada com cabeçalho de navegador, e só `application/json`.
- Outro programa rodando no mesmo computador ainda consegue chamar o add-in. A ferramenta `executar_codigo` roda C# dentro do Revit, então só vale instalar em máquina de confiança.
