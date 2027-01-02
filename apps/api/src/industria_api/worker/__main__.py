"""Un « __main__ » de paquet n'est pas rechargé par les processus enfants : ils ne portent donc ni
SQLAlchemy ni la configuration de la base."""

from industria_api.worker import main

main()
