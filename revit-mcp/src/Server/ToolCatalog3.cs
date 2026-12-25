// Ferramentas de documentação do executivo (nov/2026): folhas, vistas, viewports, etiquetas, famílias.
static class ToolCatalog3
{
    public const string Json = """
[
 {
  "name": "doc_resources",
  "description": "Recursos de documentação do arquivo (ou de outro arquivo aberto): carimbos, modelos de vista, tipos de vista, tipos de viewport, tipos de etiqueta por categoria, tabelas, legendas, arquivos abertos e (what=['views']) todas as vistas com escala, modelo e em que folha estão. Só leitura.",
  "inputSchema": {
   "type": "object",
   "properties": {
    "what": {
     "type": "array",
     "items": {
      "type": "string"
     },
     "description": "titleblocks | view_templates | view_types | viewport_types | tag_types | schedules | legends | open_documents | views. Vazio = tudo menos views."
    },
    "contains": {
     "type": "string",
     "description": "filtro por texto"
    },
    "document": {
     "type": "string",
     "description": "título de outro arquivo aberto (padrão: o ativo)"
    }
   }
  }
 },
 {
  "name": "sheet_layout",
  "description": "Conteúdo das folhas: carimbo (tipo e limites em m na folha), viewports (vista, tipo, escala, modelo, centro e tamanho em m) e tabelas colocadas. Use antes de posicionar vistas. Só leitura.",
  "inputSchema": {
   "type": "object",
   "properties": {
    "sheet_ids": {
     "type": "array",
     "items": {
      "type": "integer"
     }
    },
    "contains": {
     "type": "string",
     "description": "número/nome contém"
    }
   }
  }
 },
 {
  "name": "create_sheets",
  "description": "Cria folhas em lote com carimbo, número, nome e parâmetros (ex.: VERSÃO, ARQUIVO DIGITAL). Pula números que já existem. Altera o modelo: explique o plano, rode com dry_run=true e só execute depois do 'pode' do usuário.",
  "inputSchema": {
   "type": "object",
   "properties": {
    "titleblock": {
     "type": "string",
     "description": "'Família:Tipo' ou id, padrão para todas"
    },
    "sheets": {
     "type": "array",
     "items": {
      "type": "object",
      "properties": {
       "number": {
        "type": "string"
       },
       "name": {
        "type": "string"
       },
       "titleblock": {
        "type": "string"
       },
       "params": {
        "type": "object"
       }
      }
     }
    },
    "dry_run": {
     "type": "boolean",
     "default": false,
     "description": "true = simula e desfaz (nada muda)"
    }
   },
   "required": [
    "sheets"
   ]
  }
 },
 {
  "name": "create_views",
  "description": "Cria vistas em lote: kind = floor_plan | ceiling_plan (level), duplicate (source + mode independent|with_detailing|dependent; serve também para tabelas), section (p1,p2 [x,y] m; olha para a esquerda de quem anda de p1 para p2 — igual desenhar o corte no Revit; flip inverte; z_min, z_max em m absolutos; depth = profundidade em m), elevation (point [x,y], look [dx,dy] = para onde a câmera olha, plan_view onde fica o marcador), drafting. Cada item aceita também name, template, scale, detail_level, crop_to_elements, crop_box, crop_active, annotation_crop, params. Altera o modelo: explique o plano, rode com dry_run=true e só execute depois do 'pode' do usuário.",
  "inputSchema": {
   "type": "object",
   "properties": {
    "views": {
     "type": "array",
     "items": {
      "type": "object",
      "properties": {
       "kind": {
        "type": "string"
       },
       "level": {
        "type": "string"
       },
       "view_type": {
        "type": "string",
        "description": "nome do tipo de vista (ex.: CORTE_200, ELEVAÇÃO-300)"
       },
       "source": {
        "type": "string"
       },
       "mode": {
        "type": "string"
       },
       "p1": {
        "type": "array",
        "items": {
         "type": "number"
        },
        "description": "[x, y] em metros"
       },
       "p2": {
        "type": "array",
        "items": {
         "type": "number"
        },
        "description": "[x, y] em metros"
       },
       "flip": {
        "type": "boolean"
       },
       "z_min": {
        "type": "number"
       },
       "z_max": {
        "type": "number"
       },
       "depth": {
        "type": "number"
       },
       "point": {
        "type": "array",
        "items": {
         "type": "number"
        },
        "description": "[x, y] em metros"
       },
       "look": {
        "type": "array",
        "items": {
         "type": "number"
        },
        "description": "[x, y] em metros"
       },
       "plan_view": {
        "type": "string"
       },
       "name": {
        "type": "string"
       },
       "find": {
        "type": "string",
        "description": "trecho do nome a trocar"
       },
       "replace": {
        "type": "string"
       },
       "template": {
        "type": "string",
        "description": "nome ou id do modelo de vista; '' ou 'nenhum' remove"
       },
       "scale": {
        "type": "integer",
        "description": "ex.: 50 para 1:50"
       },
       "detail_level": {
        "type": "string",
        "description": "baixo | medio | alto"
       },
       "crop_to_elements": {
        "type": "object",
        "description": "ajusta o recorte aos elementos visíveis na vista",
        "properties": {
         "categories": {
          "type": "array",
          "items": {
           "type": "string"
          }
         },
         "element_ids": {
          "type": "array",
          "items": {
           "type": "integer"
          }
         },
         "margin": {
          "type": "number",
          "description": "folga em metros (padrão 1,0)"
         }
        }
       },
       "crop_box": {
        "type": "object",
        "properties": {
         "min": {
          "type": "array",
          "items": {
           "type": "number"
          },
          "description": "[x, y] em metros"
         },
         "max": {
          "type": "array",
          "items": {
           "type": "number"
          },
          "description": "[x, y] em metros"
         }
        },
        "description": "recorte por cantos em coordenadas do modelo (m)"
       },
       "crop_active": {
        "type": "boolean"
       },
       "crop_visible": {
        "type": "boolean"
       },
       "annotation_crop": {
        "type": "boolean"
       },
       "params": {
        "type": "object",
        "description": "{nome do parâmetro: valor} (ex.: 'Título na folha')"
       }
      },
      "required": [
       "kind"
      ]
     }
    },
    "dry_run": {
     "type": "boolean",
     "default": false,
     "description": "true = simula e desfaz (nada muda)"
    }
   },
   "required": [
    "views"
   ]
  }
 },
 {
  "name": "set_views",
  "description": "Configura vistas existentes em lote: nome (find/replace), modelo de vista, escala, nível de detalhe, recorte (ajustar aos elementos ou por caixa), recorte de anotação e parâmetros. Altera o modelo: explique o plano, rode com dry_run=true e só execute depois do 'pode' do usuário.",
  "inputSchema": {
   "type": "object",
   "properties": {
    "view_ids": {
     "type": "array",
     "items": {
      "type": "integer"
     }
    },
    "dry_run": {
     "type": "boolean",
     "default": false,
     "description": "true = simula e desfaz (nada muda)"
    },
    "name": {
     "type": "string"
    },
    "find": {
     "type": "string",
     "description": "trecho do nome a trocar"
    },
    "replace": {
     "type": "string"
    },
    "template": {
     "type": "string",
     "description": "nome ou id do modelo de vista; '' ou 'nenhum' remove"
    },
    "scale": {
     "type": "integer",
     "description": "ex.: 50 para 1:50"
    },
    "detail_level": {
     "type": "string",
     "description": "baixo | medio | alto"
    },
    "crop_to_elements": {
     "type": "object",
     "description": "ajusta o recorte aos elementos visíveis na vista",
     "properties": {
      "categories": {
       "type": "array",
       "items": {
        "type": "string"
       }
      },
      "element_ids": {
       "type": "array",
       "items": {
        "type": "integer"
       }
      },
      "margin": {
       "type": "number",
       "description": "folga em metros (padrão 1,0)"
      }
     }
    },
    "crop_box": {
     "type": "object",
     "properties": {
      "min": {
       "type": "array",
       "items": {
        "type": "number"
       },
       "description": "[x, y] em metros"
      },
      "max": {
       "type": "array",
       "items": {
        "type": "number"
       },
       "description": "[x, y] em metros"
      }
     },
     "description": "recorte por cantos em coordenadas do modelo (m)"
    },
    "crop_active": {
     "type": "boolean"
    },
    "crop_visible": {
     "type": "boolean"
    },
    "annotation_crop": {
     "type": "boolean"
    },
    "params": {
     "type": "object",
     "description": "{nome do parâmetro: valor} (ex.: 'Título na folha')"
    }
   },
   "required": [
    "view_ids"
   ]
  }
 },
 {
  "name": "place_views",
  "description": "Coloca vistas e tabelas nas folhas. x,y = centro do viewport (ou ponto de inserção da tabela) em metros na folha; sem x,y centraliza na área útil do carimbo (reserve_right desconta a faixa do carimbo, padrão 0,20 m). Vista que já está em outra folha é recusada (duplique antes). Altera o modelo: explique o plano, rode com dry_run=true e só execute depois do 'pode' do usuário.",
  "inputSchema": {
   "type": "object",
   "properties": {
    "viewport_type": {
     "type": "string",
     "description": "tipo padrão (ex.: TITULO SEM LINHA)"
    },
    "placements": {
     "type": "array",
     "items": {
      "type": "object",
      "properties": {
       "sheet_id": {
        "type": "integer"
       },
       "view_id": {
        "type": "string",
        "description": "id ou nome da vista/tabela"
       },
       "x": {
        "type": "number"
       },
       "y": {
        "type": "number"
       },
       "viewport_type": {
        "type": "string"
       },
       "reserve_right": {
        "type": "number"
       }
      },
      "required": [
       "sheet_id",
       "view_id"
      ]
     }
    },
    "dry_run": {
     "type": "boolean",
     "default": false,
     "description": "true = simula e desfaz (nada muda)"
    }
   },
   "required": [
    "placements"
   ]
  }
 },
 {
  "name": "set_viewports",
  "description": "Move viewports/tabelas na folha (x,y em m), troca o tipo do viewport ou remove da folha (delete=true; a vista continua existindo). Altera o modelo: explique o plano, rode com dry_run=true e só execute depois do 'pode' do usuário.",
  "inputSchema": {
   "type": "object",
   "properties": {
    "changes": {
     "type": "array",
     "items": {
      "type": "object",
      "properties": {
       "viewport_id": {
        "type": "integer"
       },
       "x": {
        "type": "number"
       },
       "y": {
        "type": "number"
       },
       "viewport_type": {
        "type": "string"
       },
       "delete": {
        "type": "boolean"
       }
      },
      "required": [
       "viewport_id"
      ]
     }
    },
    "dry_run": {
     "type": "boolean",
     "default": false,
     "description": "true = simula e desfaz (nada muda)"
    }
   },
   "required": [
    "changes"
   ]
  }
 },
 {
  "name": "tag_elements",
  "description": "Etiqueta em lote os elementos visíveis nas vistas (portas, janelas, ambientes, paredes, qualquer categoria com etiqueta). Pula o que já tem etiqueta na vista. Sem tag_type usa a etiqueta padrão carregada da categoria. Ambientes usam etiqueta de ambiente no ponto do ambiente. offset_mm = deslocamento no papel [dx, dy] mm. Altera o modelo: explique o plano, rode com dry_run=true e só execute depois do 'pode' do usuário.",
  "inputSchema": {
   "type": "object",
   "properties": {
    "view_ids": {
     "type": "array",
     "items": {
      "type": "integer"
     }
    },
    "categories": {
     "type": "array",
     "items": {
      "type": "string"
     },
     "description": "ex.: OST_Doors, OST_Windows, OST_Rooms ou nome em português"
    },
    "tag_type": {
     "type": "string",
     "description": "'Família:Tipo' ou id da etiqueta"
    },
    "leader": {
     "type": "boolean"
    },
    "orientation": {
     "type": "string",
     "description": "horizontal | vertical"
    },
    "offset_mm": {
     "type": "array",
     "items": {
      "type": "number"
     }
    },
    "skip_tagged": {
     "type": "boolean",
     "default": true
    },
    "include_group_members": {
     "type": "boolean",
     "default": true
    },
    "element_ids": {
     "type": "array",
     "items": {
      "type": "integer"
     }
    },
    "max": {
     "type": "integer",
     "default": 3000
    },
    "dry_run": {
     "type": "boolean",
     "default": false,
     "description": "true = simula e desfaz (nada muda)"
    }
   },
   "required": [
    "view_ids",
    "categories"
   ]
  }
 },
 {
  "name": "load_family_file",
  "description": "Carrega famílias .rfa do PC no projeto (ex.: etiquetas, carimbos). overwrite=true recarrega se já existir. Altera o modelo: explique o plano, rode com dry_run=true e só execute depois do 'pode' do usuário.",
  "inputSchema": {
   "type": "object",
   "properties": {
    "path": {
     "type": "string"
    },
    "paths": {
     "type": "array",
     "items": {
      "type": "string"
     }
    },
    "overwrite": {
     "type": "boolean"
    },
    "dry_run": {
     "type": "boolean",
     "default": false,
     "description": "true = simula e desfaz (nada muda)"
    }
   }
  }
 },
 {
  "name": "copy_from_document",
  "description": "Copia elementos/tipos de outro arquivo aberto no Revit para o ativo (ex.: tipos de etiqueta, modelos de vista, legendas, tabelas). Pegue os ids com doc_resources(document=...). Tipos com mesmo nome: usa os do destino. Altera o modelo: explique o plano, rode com dry_run=true e só execute depois do 'pode' do usuário.",
  "inputSchema": {
   "type": "object",
   "properties": {
    "document": {
     "type": "string",
     "description": "título (ou parte) do arquivo aberto de origem"
    },
    "element_ids": {
     "type": "array",
     "items": {
      "type": "integer"
     }
    },
    "dry_run": {
     "type": "boolean",
     "default": false,
     "description": "true = simula e desfaz (nada muda)"
    }
   },
   "required": [
    "document",
    "element_ids"
   ]
  }
 }
]
""";
}
