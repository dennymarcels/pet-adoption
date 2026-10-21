def add_derived_features(listings):
    listings = listings.copy()
    listings["tem_nome"] = listings["nome"].notna().astype(int)
    listings["tamanho_descricao"] = listings["descricao"].fillna("").str.len()
    return listings
