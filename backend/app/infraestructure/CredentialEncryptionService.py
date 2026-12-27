from cryptography.fernet import Fernet
from pydantic import SecretStr

"""
Encrypt MCP credentials before storage and decrypt them for outbound requests.
"""
class CredentialEncryptionService:

    """
    Initialize Fernet with the configured application key.
    """
    def __init__(self, key: SecretStr) -> None:
        
        self.fernet = Fernet(key.get_secret_value().encode())

    """
    Return the encrypted token as text for database storage.
    """
    def encrypt(self, secret: SecretStr) -> str:
        
        return self.fernet.encrypt(secret.get_secret_value().encode()).decode()

    """
    Decode the stored token and keep its plaintext wrapped as a secret.
    """
    def decrypt(self, encrypted_secret: str) -> SecretStr:

        return SecretStr(self.fernet.decrypt(encrypted_secret.encode()).decode())