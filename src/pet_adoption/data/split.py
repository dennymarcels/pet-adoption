from sklearn.model_selection import train_test_split

TEST_SIZE = 0.2  # fração reservada para a avaliação final
RANDOM_STATE = 42  # semente da separação entre treino e teste


def split(data):
    train_index, test_index = train_test_split(
        data.index,
        test_size=TEST_SIZE,
        stratify=data["alvo"],
        random_state=RANDOM_STATE,
    )
    return data.loc[train_index], data.loc[test_index]
