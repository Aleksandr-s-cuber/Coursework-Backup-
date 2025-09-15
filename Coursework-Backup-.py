import sys
import time
import requests
import json
from tqdm import tqdm
import os
import logging
from typing import Dict, Any



logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# Константы
VK_API_URL = 'https://api.vk.com/method/photos.get'
YANDEX_DISK_API_URL = "https://cloud-api.yandex.net/v1/disk/resources"

# Получение токенов из переменных окружения
token_Vk = os.environ.get("VK_TOKEN")
disk_token = os.environ.get("YANDEX_DISK_TOKEN")

if not token_Vk or not disk_token:
    logging.error("Необходимо установить переменные окружения VK_TOKEN и YANDEX_DISK_TOKEN")
    raise ValueError("Необходимо установить переменные окружения VK_TOKEN и YANDEX_DISK_TOKEN")


def photo_time_convert(time_unix: int) -> str:
    """Конвертирует время из Unix timestamp в строку формата MM/DD/YYYY."""
    time_utc = time.gmtime(time_unix)
    str_date = time.strftime("%m%d%Y", time_utc) # Изменен формат для использования в имени файла
    return str_date


class UserVk:
    """Класс для работы с VK API."""

    def __init__(self):
        self.vk_id = input("Введите ID пользователя VK: ")
        self.token_Vk = os.environ.get("VK_TOKEN")
        self.quantity_photo = int(input('Введите количество фотографий для выгрузки: '))
        self.version = '5.198'
        self.params = {
            'access_token': self.token_Vk,
            'v': self.version,
            'owner_id': self.vk_id
        }

    def get_photos_info(self) -> Dict[str, Any]:
        """Получает информацию о фотографиях из VK."""
        try:
            response = requests.get(VK_API_URL, params={
                **self.params,
                'album_id': 'profile',
                'extended': 1,
                'photo_sizes': 1,
                'count': self.quantity_photo
            })
            response.raise_for_status()
            data = response.json()

            photos_info = []
            for item in data['response']['items']:
                likes_count = item['likes']['count']
                date = photo_time_convert(item['date'])

                # Find largest photo size
                max_size_url = max(item['sizes'], key=lambda size: size['width'] * size['height'])['url']  # type: ignore
                photo_id = item['id']  # Получаем ID фото для уникальности

                file_name = f"{likes_count}_likes_{date}_{photo_id}.jpg" # Добавляем ID фото
                photos_info.append({'file_name': file_name, 'url': max_size_url})


            return {'info': photos_info}

        except requests.exceptions.RequestException as e:
            logging.error(f"Ошибка при запросе к VK API: {e}")
            raise SystemExit(f"Ошибка при запросе к VK API: {e}")
        except KeyError as e:
             logging.error(f"Отсутствует ключ в ответе VK API: {e}")
             raise SystemExit(f"Отсутствует ключ в ответе VK API: {e}.  Полный ответ: {data}")


class UserYandex:
    """Класс для загрузки фотографий на Яндекс.Диск."""

    def __init__(self, token: str, folder_path: str) -> None:
        """
        Инициализирует объект UserYandex.

        Args:
            token: OAuth-токен для доступа к Яндекс.Диску.
            folder_path: Путь к папке на Яндекс.Диске.
        """
        self.token = token
        self.url = YANDEX_DISK_API_URL
        self.folder_path = folder_path
        self.headers = {
            "Authorization": f"OAuth {self.token}",
            "Content-Type": "application/json"
        }

    def create_folder(self) -> str:
        """Создает папку на Яндекс.Диске по указанному пути."""
        params = {"path": self.folder_path}
        try:
            response = requests.put(self.url, headers=self.headers, params=params)
            response.raise_for_status()

            if response.status_code == 409:
                return f'Папка /{self.folder_path} уже существует. Файлы будут загружены туда.'
            elif response.status_code == 201:
                return f'Папка /{self.folder_path} успешно создана.'
            else:
                logging.error(f"Неизвестный код ответа при создании папки: {response.status_code}")
                raise requests.exceptions.RequestException(f"Неизвестный код ответа: {response.status_code}")


        except requests.exceptions.RequestException as e:
            logging.error(f"Ошибка при создании папки: {e}")
            raise SystemExit(f"Ошибка при создании папки: {e}")

    def delete_folder(self) -> None:
        """Удаляет папку на Яндекс.Диске."""
        params = {"path": self.folder_path, "permanently": "true"}
        try:
            response = requests.delete(self.url, headers=self.headers, params=params)
            response.raise_for_status()
            # Don't raise an exception if the folder doesn't exist
            if response.status_code == 404:
                logging.info(f"Папка '{self.folder_path}' не существует.")
            return
        except requests.exceptions.RequestException as e:
            logging.error(f"Ошибка при удалении папки: {e}")
            raise SystemExit(f"Ошибка при удалении папки: {e}")


    def _get_upload_link(self, file_name: str) -> str:
        """Получает ссылку для загрузки файла на Яндекс.Диск."""
        upload_url = self.url + "/upload"
        params = {"path": f"{self.folder_path}/{file_name}", "overwrite": "false"}
        try:
            response = requests.get(upload_url, headers=self.headers, params=params)
            response.raise_for_status()
            return response.json().get("href")
        except requests.exceptions.RequestException as e:
            logging.error(f"Ошибка при получении ссылки для загрузки {file_name}: {e}")
            return None

    def _upload_file(self, file_name: str, photo_url: str) -> None:
        """Загружает один файл на Яндекс.Диск."""
        href = self._get_upload_link(file_name)
        if not href:
            logging.error(f"Не удалось получить ссылку для загрузки {file_name}")
            return

        try:
            response = requests.get(photo_url)
            response.raise_for_status()
            with requests.put(href, headers={'Content-Type': 'image/jpeg'}, data=response.content) as upload_response:
                upload_response.raise_for_status()


            if upload_response.status_code == 201:
                logging.info(f"Файл {file_name} успешно загружен.")
            elif upload_response.status_code == 202:
                logging.info(f"Файл {file_name} уже загружается.")
            else:
                logging.error(f"Неизвестный код ответа при загрузке файла {file_name}: {upload_response.status_code}")

        except requests.exceptions.RequestException as e:
            logging.error(f"Ошибка при загрузке {file_name}: {e}")

    def upload_files(self, info_list: Dict[str, Any]) -> str:
        """Загружает фотографии на Яндекс.Диск."""

        try:
            print(self.create_folder())
            info = info_list['info']

            for index in tqdm(range(len(info)), desc="Загрузка файлов", unit="Файл"):
                file_name = info[index]['file_name']
                photo_url = info[index]['url']
                self._upload_file(file_name, photo_url)  # Removed session context


        except requests.exceptions.RequestException as e:
            self.delete_folder()  # Clean up partially uploaded files
            raise SystemExit(f"Ошибка во время загрузки файлов: {e}. Папка удалена.")


if __name__ == '__main__':
    json_name = input('Введите название папки на яндекс диске: ')
    vk = UserVk()  # vk_id and quantity_photo are now prompted
    try:
        vk_info = vk.get_photos_info()  # Get Vk info early, before creating files
        with open(json_name + ".json", "w", encoding="utf-8") as file:
            json.dump(vk_info, file, indent=4, ensure_ascii=False)  # ensure_ascii=False for proper UTF-8 encoding
    except Exception as e:
        logging.exception("Ошибка при получении информации о фотографиях или записи в JSON") # Log full exception
        raise SystemExit(f"Ошибка при получении информации о фотографиях или записи в JSON: {e}")  # Exit cleanly

    yandex = UserYandex(disk_token, json_name)  # Pass the vk_info
    try:
        print(yandex.upload_files(vk_info))
    except Exception as e:
        logging.exception(f"Не удалось загрузить фотографии на Яндекс.Диск: {e}")
        sys.exit(1)