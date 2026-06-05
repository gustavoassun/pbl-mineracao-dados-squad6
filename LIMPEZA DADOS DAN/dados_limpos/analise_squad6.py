import pandas as pd

# Carregando a base do Danilo (Vendas e Lucro)
df_vendas = pd.read_csv('vendas_dashboard.csv', sep=';')

# Criando um mapeamento de Subcategorias baseado nas palavras-chave dos produtos
def mapear_subcategoria(produto):
    p = str(produto).upper()
    if 'GUARDA-ROUPA' in p or 'ROUPEIRO' in p: return 'Dormitório (Guarda-Roupas)'
    if 'CAMA' in p or 'COLCHAO' in p: return 'Dormitório (Camas/Colchões)'
    if 'SOFA' in p or 'ESTOFADO' in p: return 'Sala (Sofás/Estofados)'
    if 'AIR FRYER' in p or 'FRITADEIRA' in p: return 'Eletro (Cozinha Pequena)'
    if 'GELADEIRA' in p or 'REFRIGERADOR' in p: return 'Eletro (Refrigeração)'
    if 'AR-CONDICIONADO' in p or 'SPLIT' in p: return 'Climatização'
    if 'ADEGA' in p: return 'Decoração (Adegas)'
    if 'ARMÁRIO' in p or 'ARMARIO' in p: return 'Cozinha (Armários)'
    return 'Outros'

df_vendas['sub_categoria_refinada'] = df_vendas['produto'].apply(mapear_subcategoria)

# Verificando a rentabilidade por essas novas subcategorias
analise_sub = df_vendas.groupby('sub_categoria_refinada').agg({
    'venda_total_r': 'sum',
    'lucro_calc': 'sum',
    'margem_calc': 'mean'
}).reset_index().sort_values(by='margem_calc', ascending=False)

print(analise_sub)
df_vendas.to_csv('vendas_com_subcategorias.csv', index=False, sep=';')