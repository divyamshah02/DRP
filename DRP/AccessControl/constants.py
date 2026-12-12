SCOPE_OWN = 'own'
SCOPE_TEAM = 'team'
SCOPE_DEPARTMENT = 'department'
SCOPE_BRANCH = 'branch'
SCOPE_ORGANIZATION = 'organization'

# Order matters: a wider scope includes the narrower ones.
SCOPE_CHOICES = [
    (SCOPE_OWN, 'Own records'),
    (SCOPE_TEAM, 'Own and team records'),
    (SCOPE_DEPARTMENT, 'Department records'),
    (SCOPE_BRANCH, 'Branch records'),
    (SCOPE_ORGANIZATION, 'All records'),
]
SCOPE_RANK = {key: rank for rank, (key, _) in enumerate(SCOPE_CHOICES)}
RANK_SCOPE = {rank: key for key, rank in SCOPE_RANK.items()}

WILDCARD = '*'
