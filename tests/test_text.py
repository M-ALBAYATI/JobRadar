from jobwatch.core.text import contains_word, fold, tr_lower


def test_tr_lower_dotted_and_dotless_i():
    assert tr_lower("IŞIK") == "ışık"
    assert tr_lower("İSTANBUL") == "istanbul"
    assert tr_lower("DIŞ") == "dış"


def test_fold_turkish_title():
    assert fold("Yazılım Geliştirici") == "yazilim gelistirici"
    assert fold("Kıdemli .NET Geliştirici (İstanbul)") == "kidemli net gelistirici istanbul"
    assert fold("Çağrı Merkezi Müşteri Temsilcisi") == "cagri merkezi musteri temsilcisi"


def test_fold_keeps_c_sharp_and_collapses_whitespace():
    assert fold("  C#   /  C++  Developer ") == "c# c++ developer"
    assert fold("") == ""


def test_contains_word_boundaries():
    assert contains_word("senior backend developer", "backend")
    assert not contains_word("frontend developer", "end")
    assert contains_word(fold("C# Developer"), fold("C#"))


def test_contains_word_tolerates_turkish_suffix_only_for_long_keywords():
    assert contains_word(fold("Yazılım Geliştirme Stajyeri"), "stajyer")
    assert contains_word("kidemli yazilim uzmani", "uzman")
    assert not contains_word("google cloud", "go")
    assert not contains_word("salesforce developer", "sales")
