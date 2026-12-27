from base64 import b64decode, urlsafe_b64encode

from cryptography.fernet import Fernet, InvalidToken
from pydantic import SecretStr

from app.exceptions.custom_exceptions.MCPExceptions import MCPCredentialError

"""
Encrypt MCP credentials before storage and decrypt them for outbound requests.
"""
class CredentialEncryptionService:

    """
    Initialize Fernet with the configured application key.
    """
    def __init__(self, key: SecretStr) -> None:
        
        try:
            raw_key = key.get_secret_value().encode('ascii')
            decoded_key = b64decode(raw_key, altchars=b'-_', validate=True)
            if urlsafe_b64encode(decoded_key) != raw_key:
                raise ValueError
            self.fernet = Fernet(raw_key)
        except ValueError:
            raise MCPCredentialError("MCP_ENCRYPTION_KEY must be a valid Fernet key.") from None

    """
    Return the encrypted token as text for database storage.
    """
    def encrypt(self, secret: SecretStr) -> str:
        
        try:
            return self.fernet.encrypt(secret.get_secret_value().encode()).decode()
        except (ValueError, OverflowError):
            raise MCPCredentialError("Unable to encrypt the MCP credential.") from None

    """
    Decode the stored token and keep its plaintext wrapped as a secret.
    """
    def decrypt(self, encrypted_secret: str) -> SecretStr:

        try:
            token = self.fernet.decrypt(encrypted_secret.encode()).decode()
        except (InvalidToken, ValueError):
            raise MCPCredentialError("Unable to decrypt the stored MCP credential.") from None

        return SecretStr(token)