def label_is_available(transaction_id, event_time, label_available_at, label, cutoff):
    if not transaction_id:
        raise ValueError("transaction_id est obligatoire")
    if type(label) is not int or label not in (0, 1):
        raise ValueError("label doit être 0 ou 1")
    for date in (event_time, label_available_at, cutoff):
        if date.tzinfo is None or date.utcoffset() is None:
            raise ValueError("Les dates doivent contenir un fuseau horaire")
    if label_available_at < event_time:
        raise ValueError("Un label ne peut pas précéder la transaction")
    # On attend la confirmation avant de rendre le label disponible
    return label_available_at <= cutoff
