// Ferramentas novas (nov/2026): status/jobs, escadas, modelagem, documentação, script.
static class ToolCatalog2
{
    public const string Json = """
[
 {
  "name": "revit_status",
  "description": "Diz se o Revit está livre para comandos e lista diálogos/janelas abertos (funciona mesmo com o Revit travado num diálogo). Use quando uma ferramenta der timeout ou ficar 'pending'.",
  "inputSchema": {
   "type": "object",
   "properties": {}
  }
 },
 {
  "name": "job_status",
  "description": "Consulta (ou cancela, se ainda não começou) um pedido que voltou como pending=true por demorar mais de ~50 s (ex.: exportações grandes).",
  "inputSchema": {
   "type": "object",
   "properties": {
    "job_id": {
     "type": "string"
    },
    "cancel": {
     "type": "boolean",
     "default": false,
     "description": "Cancelar se ainda não começou"
    }
   },
   "required": [
    "job_id"
   ]
  }
 },
 {
  "name": "group_info",
  "description": "Grupos de modelo: membros por categoria, grupos aninhados, membros fixados, todas as instâncias do tipo (com nº de membros e grupo pai) e possíveis excluídos. Aceita o id do grupo ou de um membro (ou a seleção). list_all=true lista todos os tipos de grupo.",
  "inputSchema": {
   "type": "object",
   "properties": {
    "element_id": {
     "type": "integer"
    },
    "list_all": {
     "type": "boolean",
     "default": false
    },
    "limit": {
     "type": "integer",
     "default": 300
    }
   }
  }
 },
 {
  "name": "find_elements",
  "description": "Busca elementos com filtros combinados (categoria, tipo, família, nível, dentro/fora de grupo, condições por parâmetro) SEM o limite de 2000. Devolve ids_for_select_by_id (pronto pro 'Selecionar por ID'), resumo opcional por type/level/category/group ou por um parâmetro, e campos extras.",
  "inputSchema": {
   "type": "object",
   "properties": {
    "category": {
     "type": "string",
     "description": "Categoria (nome no Revit, ex.: 'Paredes', ou OST_Walls)"
    },
    "categories": {
     "type": "array",
     "items": {
      "type": "string"
     },
     "description": "Várias categorias"
    },
    "type_contains": {
     "type": "string",
     "description": "Nome do tipo contém"
    },
    "family_contains": {
     "type": "string",
     "description": "Nome da família contém"
    },
    "level": {
     "type": "string",
     "description": "Nome do nível contém (ex.: 'N.A.')"
    },
    "level_equals": {
     "type": "string",
     "description": "Nome exato do nível"
    },
    "in_group": {
     "type": "string",
     "description": "'true' = só membros de grupo, 'false' = só fora de grupo, 'any' (padrão)"
    },
    "where": {
     "type": "array",
     "items": {
      "type": "object",
      "properties": {
       "parameter": {
        "type": "string",
        "description": "nome do parâmetro (instância ou tipo)"
       },
       "builtin": {
        "type": "string",
        "description": "BuiltInParameter"
       },
       "op": {
        "type": "string",
        "description": "equals | not_equals | contains | not_contains | starts_with | gt | gte | lt | lte | empty | not_empty | exists"
       },
       "value": {
        "type": "string",
        "description": "valor; números em m, m², m³ ou graus"
       }
      },
      "required": [
       "op"
      ]
     },
     "description": "Condições por parâmetro (todas precisam valer)"
    },
    "active_view_only": {
     "type": "boolean",
     "default": false,
     "description": "Só o que aparece na vista ativa"
    },
    "selection_only": {
     "type": "boolean",
     "default": false,
     "description": "Só o que está selecionado no Revit"
    },
    "fields": {
     "type": "array",
     "items": {
      "type": "string"
     },
     "description": "Parâmetros para mostrar em cada elemento"
    },
    "group_by": {
     "type": "string",
     "description": "type | level | category | group | <nome de parâmetro>"
    },
    "ids_only": {
     "type": "boolean",
     "default": false
    },
    "limit": {
     "type": "integer",
     "default": 200
    }
   }
  }
 },
 {
  "name": "set_parameter_bulk",
  "description": "Altera o mesmo parâmetro em vários elementos numa transação só (tudo ou nada; nunca abre diálogo no Revit). Números nas unidades do projeto (ex.: '0.25', '25 cm'). on_type=true altera o tipo. Altera o modelo: explique o plano, rode com dry_run=true e só execute depois do 'pode' do usuário.",
  "inputSchema": {
   "type": "object",
   "properties": {
    "element_ids": {
     "type": "array",
     "items": {
      "type": "integer"
     },
     "description": "Lista de IDs de elementos"
    },
    "parameter": {
     "type": "string"
    },
    "builtin": {
     "type": "string"
    },
    "value": {
     "type": "string"
    },
    "on_type": {
     "type": "boolean",
     "default": false
    },
    "dry_run": {
     "type": "boolean",
     "default": false,
     "description": "true = só simula/mostra o plano e desfaz (nada muda no modelo). Rode SEMPRE primeiro com dry_run=true e mostre ao usuário."
    },
    "limit": {
     "type": "integer",
     "default": 100
    }
   },
   "required": [
    "element_ids",
    "value"
   ]
  }
 },
 {
  "name": "quantitativo",
  "description": "Soma quantidades dentro do Revit: contagem, área (m²), volume (m³) e comprimento (m) por tipo, categoria, material (inclui camadas e pintura) e/ou nível. Mesmos filtros do find_elements. Opcional: salva CSV (separador ';', decimal com vírgula).",
  "inputSchema": {
   "type": "object",
   "properties": {
    "category": {
     "type": "string",
     "description": "Categoria (nome no Revit, ex.: 'Paredes', ou OST_Walls)"
    },
    "categories": {
     "type": "array",
     "items": {
      "type": "string"
     },
     "description": "Várias categorias"
    },
    "type_contains": {
     "type": "string",
     "description": "Nome do tipo contém"
    },
    "family_contains": {
     "type": "string",
     "description": "Nome da família contém"
    },
    "level": {
     "type": "string",
     "description": "Nome do nível contém (ex.: 'N.A.')"
    },
    "level_equals": {
     "type": "string",
     "description": "Nome exato do nível"
    },
    "in_group": {
     "type": "string",
     "description": "'true' = só membros de grupo, 'false' = só fora de grupo, 'any' (padrão)"
    },
    "where": {
     "type": "array",
     "items": {
      "type": "object",
      "properties": {
       "parameter": {
        "type": "string",
        "description": "nome do parâmetro (instância ou tipo)"
       },
       "builtin": {
        "type": "string",
        "description": "BuiltInParameter"
       },
       "op": {
        "type": "string",
        "description": "equals | not_equals | contains | not_contains | starts_with | gt | gte | lt | lte | empty | not_empty | exists"
       },
       "value": {
        "type": "string",
        "description": "valor; números em m, m², m³ ou graus"
       }
      },
      "required": [
       "op"
      ]
     },
     "description": "Condições por parâmetro (todas precisam valer)"
    },
    "active_view_only": {
     "type": "boolean",
     "default": false,
     "description": "Só o que aparece na vista ativa"
    },
    "selection_only": {
     "type": "boolean",
     "default": false,
     "description": "Só o que está selecionado no Revit"
    },
    "group_by": {
     "type": "string",
     "description": "type (padrão) | type_level | category | category_level | material | material_level"
    },
    "csv_path": {
     "type": "string",
     "description": "Caminho do .csv no Windows (opcional)"
    }
   }
  }
 },
 {
  "name": "audit_model",
  "description": "Auditoria do modelo: avisos do Revit agrupados (com ids de exemplo), tipos de família não usados, famílias no local, CADs importados, vínculos, ambientes não colocados/não fechados, vistas e tabelas fora de folha, nº de grupos. level_check_categories mostra a contagem por nível (acha elementos no N.A. em vez do N.O.).",
  "inputSchema": {
   "type": "object",
   "properties": {
    "limit": {
     "type": "integer",
     "default": 25
    },
    "level_check_categories": {
     "type": "array",
     "items": {
      "type": "string"
     }
    }
   }
  }
 },
 {
  "name": "list_sheets",
  "description": "Lista as folhas: id, número, nome, nº de vistas, revisão atual e parâmetros pedidos em fields.",
  "inputSchema": {
   "type": "object",
   "properties": {
    "contains": {
     "type": "string",
     "description": "Número/nome contém"
    },
    "fields": {
     "type": "array",
     "items": {
      "type": "string"
     }
    }
   }
  }
 },
 {
  "name": "set_sheet_params",
  "description": "Altera folhas em lote: número, nome e parâmetros (ex.: revisão R03→R04). Modo 1: changes=[{sheet_id, number, name, params:{nome:valor}}]. Modo 2: sheet_ids + (parameter + value) e/ou (find + replace no field 'name' | 'number' | <parâmetro>). Altera o modelo: explique o plano, rode com dry_run=true e só execute depois do 'pode' do usuário.",
  "inputSchema": {
   "type": "object",
   "properties": {
    "changes": {
     "type": "array",
     "items": {
      "type": "object",
      "properties": {
       "sheet_id": {
        "type": "integer"
       },
       "number": {
        "type": "string"
       },
       "name": {
        "type": "string"
       },
       "params": {
        "type": "object"
       }
      },
      "required": [
       "sheet_id"
      ]
     }
    },
    "sheet_ids": {
     "type": "array",
     "items": {
      "type": "integer"
     },
     "description": "Lista de IDs de elementos"
    },
    "parameter": {
     "type": "string"
    },
    "value": {
     "type": "string"
    },
    "find": {
     "type": "string"
    },
    "replace": {
     "type": "string"
    },
    "field": {
     "type": "string",
     "default": "name"
    },
    "dry_run": {
     "type": "boolean",
     "default": false,
     "description": "true = só simula/mostra o plano e desfaz (nada muda no modelo). Rode SEMPRE primeiro com dry_run=true e mostre ao usuário."
    }
   }
  }
 },
 {
  "name": "read_schedule",
  "description": "Lê uma tabela do projeto (linhas e colunas como texto) e opcionalmente exporta para CSV.",
  "inputSchema": {
   "type": "object",
   "properties": {
    "schedule_id": {
     "type": "integer"
    },
    "name": {
     "type": "string",
     "description": "Nome (ou parte) da tabela"
    },
    "limit": {
     "type": "integer",
     "default": 500
    },
    "csv_path": {
     "type": "string"
    }
   }
  }
 },
 {
  "name": "list_export_setups",
  "description": "Lista as configurações de exportação DWG e PDF salvas no projeto.",
  "inputSchema": {
   "type": "object",
   "properties": {}
  }
 },
 {
  "name": "export_pdf",
  "description": "Exporta folhas/vistas para PDF, um arquivo por folha com o nome exato de file_names (mesma ordem), ou um PDF combinado. Usa uma configuração salva (setup_name) ou padrão (tamanho da folha, 100%). Confirme pasta e nomes com o usuário (dry_run).",
  "inputSchema": {
   "type": "object",
   "properties": {
    "sheet_ids": {
     "type": "array",
     "items": {
      "type": "integer"
     },
     "description": "Lista de IDs de elementos"
    },
    "view_ids": {
     "type": "array",
     "items": {
      "type": "integer"
     },
     "description": "Lista de IDs de elementos"
    },
    "folder": {
     "type": "string",
     "description": "Pasta de saída no Windows"
    },
    "file_names": {
     "type": "array",
     "items": {
      "type": "string"
     },
     "description": "Nomes dos arquivos sem extensão, na ordem dos ids"
    },
    "combine": {
     "type": "boolean",
     "default": false
    },
    "combined_name": {
     "type": "string"
    },
    "setup_name": {
     "type": "string"
    },
    "color": {
     "type": "string",
     "description": "color | gray | bw",
     "default": "color"
    },
    "dry_run": {
     "type": "boolean",
     "default": false,
     "description": "true = só simula/mostra o plano e desfaz (nada muda no modelo). Rode SEMPRE primeiro com dry_run=true e mostre ao usuário."
    }
   },
   "required": [
    "folder"
   ]
  }
 },
 {
  "name": "export_dwg",
  "description": "Exporta folhas/vistas para DWG, um arquivo por folha com o nome de file_names. Padrão: DWG único por folha (sem xrefs). setup_name = configuração DWG do projeto. Avisa caminhos longos (>230 caracteres). Confirme com o usuário (dry_run).",
  "inputSchema": {
   "type": "object",
   "properties": {
    "sheet_ids": {
     "type": "array",
     "items": {
      "type": "integer"
     },
     "description": "Lista de IDs de elementos"
    },
    "view_ids": {
     "type": "array",
     "items": {
      "type": "integer"
     },
     "description": "Lista de IDs de elementos"
    },
    "folder": {
     "type": "string"
    },
    "file_names": {
     "type": "array",
     "items": {
      "type": "string"
     }
    },
    "setup_name": {
     "type": "string"
    },
    "xrefs": {
     "type": "boolean",
     "default": false,
     "description": "true = vistas como referências externas"
    },
    "acad_version": {
     "type": "string",
     "description": "ex.: R2018"
    },
    "dry_run": {
     "type": "boolean",
     "default": false,
     "description": "true = só simula/mostra o plano e desfaz (nada muda no modelo). Rode SEMPRE primeiro com dry_run=true e mostre ao usuário."
    }
   },
   "required": [
    "folder"
   ]
  }
 },
 {
  "name": "export_ifc",
  "description": "Exporta IFC de uma vista 3D. purpose='visus' aplica o checklist AltoQi Visus (IFC2x3 CV2, dividir por nível, quantidades base, conjuntos Revit/IFC/tabelas, peças como elementos, vista ativa, nome e tipo de família, elevação IfcSite, IFC GUID, extra baixo, coordenadas compartilhadas). purpose='custom' + options para outras finalidades. SEMPRE pergunte a finalidade antes. dry_run mostra conferências: vista 3D, caixa de corte, unidades, vínculos, categorias/elementos ocultos e filtros.",
  "inputSchema": {
   "type": "object",
   "properties": {
    "purpose": {
     "type": "string",
     "description": "visus | custom"
    },
    "view_id": {
     "type": "integer",
     "description": "Vista 3D (padrão: vista ativa)"
    },
    "folder": {
     "type": "string"
    },
    "file_name": {
     "type": "string",
     "description": "Sem extensão"
    },
    "options": {
     "type": "object",
     "description": "Opções extras do exportador IFC (chave: valor), sobrescrevem o perfil"
    },
    "ignore_problems": {
     "type": "boolean",
     "default": false,
     "description": "Exportar mesmo com problemas apontados (só com OK do usuário)"
    },
    "dry_run": {
     "type": "boolean",
     "default": false,
     "description": "true = só simula/mostra o plano e desfaz (nada muda no modelo). Rode SEMPRE primeiro com dry_run=true e mostre ao usuário."
    }
   },
   "required": [
    "purpose",
    "folder"
   ]
  }
 },
 {
  "name": "executar_codigo",
  "description": "Compila e roda um trecho C# (corpo de método) dentro do Revit, para casos sem ferramenta própria. Variáveis: app, uidoc, doc, log (StringWriter). Helpers: m(metros)->pés, toM(pés)->metros. Termine com 'return <valor>;'. Com transaction=true (padrão) o código roda numa transação segura; NÃO abra Transaction no código. dry_run=true roda e desfaz tudo. Altera o modelo: explique o plano, rode com dry_run=true e só execute depois do 'pode' do usuário. Mostre o código ao usuário antes.",
  "inputSchema": {
   "type": "object",
   "properties": {
    "code": {
     "type": "string"
    },
    "usings": {
     "type": "array",
     "items": {
      "type": "string"
     }
    },
    "transaction": {
     "type": "boolean",
     "default": true
    },
    "dry_run": {
     "type": "boolean",
     "default": false,
     "description": "true = só simula/mostra o plano e desfaz (nada muda no modelo). Rode SEMPRE primeiro com dry_run=true e mostre ao usuário."
    },
    "name": {
     "type": "string",
     "description": "Nome da transação no histórico"
    }
   },
   "required": [
    "code"
   ]
  }
 }
]
""";
}
