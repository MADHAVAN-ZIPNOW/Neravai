"""Common English words plus court/property vocabulary, used only to tell real English from legacy-font gibberish.

Not a spell checker: a small list is enough, because real English prose is full of these words and
gibberish like "tpw;fpiuag;" has none of them.
"""

_COMMON = """
a about above after again against all also am an and any are as at be because been before being between both but by
can could did do does done down during each few for from further had has have having he her here hers him his how
i if in into is it its just me more most my no nor not now of off on once only or other our out over own same she
should so some such than that the their them then there these they this those through to too under until up very was
we were what when where which while who whom why will with would you your yours said shall may must upon whose
herein hereby hereof thereof thereto therein whereas hereinafter aforesaid above-mentioned
"""
_LEGAL = """
court district munsif taluk village survey schedule property deed sale receipt agreement petition petitioner
respondent plaintiff defendant advocate counsel judge judgment order decree suit appeal application affidavit
witness witnesses signed signature date dated day month year registered registrar registration document documents
number nos no vide under section act rule rules law legal case cases matter amount rupees paise only paid payment
received bank loan account finance limited company private ltd pvt branch office address road street nagar colony
north south east west boundary boundaries extent square feet acres cents house land plot site building owner
purchaser vendor vendee seller buyer mortgage mortgagor mortgagee power attorney will gift partition lease rent
tenant landlord notice reply legal heir heirs son daughter wife husband father mother late smt thiru tmt sri shri
kumari master residing resident aged years age occupation business agriculture agriculturist state government
tamil nadu india chennai cuddalore panruti collector tahsildar revenue record records register extract rural urban
fee stamp duty value market encumbrance certificate patta chitta adangal title possession enjoyment free from
claim claims charge charges litigation dispute disputes lawful absolute rights right interest interests whatsoever
hereby declare declared confirm confirmed accept accepted acknowledge acknowledged executed execute execution
duly authorised authorized behalf represented through its authorised signatory manager senior
"""

ENGLISH_WORDS = frozenset((_COMMON + _LEGAL).split())
