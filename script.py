import os
import glob

def collect_files_to_txt(output_file='collected_code.txt'):

    paths_config = [
        {
            'path': r'C:\univer\GovnoProject\calc\calcprice',
            'files': ['models.py', 'views.py', 'urls.py']
        },
        {
            'path': r'C:\univer\GovnoProject\calc\calc',
            'files': ['urls.py', 'settings.py']
        },
        {
            'path': r'C:\univer\GovnoProject\calc\calcprice\templates\calcprice',
            'files': ['*.html'],  
            'is_template': True
        }
    ]
    
    with open(output_file, 'w', encoding='utf-8') as outfile:
        for config in paths_config:
            folder_path = config['path']
            files_to_find = config['files']
            
            if not os.path.exists(folder_path):
                outfile.write(f"Папка {folder_path} не найдена!\n\n")
                continue
            
            outfile.write(f"папка {folder_path}:\n")
            
            for file_pattern in files_to_find:
                if config.get('is_template', False):
                 
                    search_pattern = os.path.join(folder_path, file_pattern)
                    html_files = glob.glob(search_pattern)
                    
                    for html_file in sorted(html_files):
                        file_name = os.path.basename(html_file)
                        outfile.write(f"файл {file_name}:\n")
                        try:
                            with open(html_file, 'r', encoding='utf-8') as infile:
                                content = infile.read()
                                outfile.write(content)
                                outfile.write("\n\n")
                        except Exception as e:
                            outfile.write(f"Ошибка чтения файла: {e}\n\n")
                else:
                  
                    for file_name in files_to_find:
                        file_path = os.path.join(folder_path, file_name)
                        
                        if os.path.exists(file_path):
                            outfile.write(f"файл {file_name}:\n")
                            try:
                                with open(file_path, 'r', encoding='utf-8') as infile:
                                    content = infile.read()
                                    outfile.write(content)
                                    outfile.write("\n\n")
                            except Exception as e:
                                outfile.write(f"Ошибка чтения файла: {e}\n\n")
                        else:
                            outfile.write(f"файл {file_name}: (не найден)\n\n")
            
            outfile.write("\n" + "="*80 + "\n\n")
    
    print(f"Готово! Все файлы собраны в {output_file}")

if __name__ == "__main__":
    collect_files_to_txt()