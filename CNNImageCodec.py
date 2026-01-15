#This code is the simplest example of image compression based on neural networks
#Comparison with JPEG is provided as well
#It is a demonstation for Information Theory course
#Written by Evgeny Belyaev, July 2024.
import os
import math
import numpy
from matplotlib import pyplot as plt
from PIL import Image
import imghdr
import tensorflow
from tensorflow import keras
from tensorflow.keras import layers
from tensorflow.keras.models import Model
#from keras import backend as K
import tensorflow.keras.backend as K

from skimage.metrics import structural_similarity as ssim

#from tensorflow.keras.callbacks import ModelCheckpoint

#import C-implementation of Witten&Neal&Cleary-1987 arithmetic coding as a external module
from EntropyCodec import *

#source folder with test images
testfolder = './test/'
#source folder with train images
trainfolder = './train/'
#size of test and train images
w=128
h=128
#If 0, then the training will be started, otherwise the model will be readed from a file
LoadModel = 0

#Number of bits for representation of the layers sample in the training process
bt = 2
#Training parameters 
epochs = 5
#epochs = 500

#Model parameters
batch_sizeM1 = 24
n1M1=128
n2M1=32
n3M1=16

#Number of images to be compressed and shown from the test folder
NumImagesToShow = 5

#Number of bits for representation of the layers sample
b = 2
# Параметры векторного квантования
b_vq = 4                      # log2 размера кодбука
VQ_K = 2 ** b_vq              # кол-во векторов в кодбуке (<= 256)
VQ_CODEBOOK = None            # сюда положим кодбук в памяти



# train_folder = './train'  
# Получаем список файлов в папке, которые заканчиваются на .jpg
# image_files = [f for f in os.listdir(train_folder) if f.endswith('.png')]

# Печатаем информацию о найденных файлах
# print(f"Найдено {len(image_files)} файлов в папке {train_folder}:")
# print(image_files)  # Выведет список файлов в папке

# Остановка выполнения кода после проверки файлов
# exit()



#Compute PSNR in RGB domain
def PSNR_RGB(image1,image2):
    width, height = image1.size
    I1 = numpy.array(image1.getdata()).reshape(image1.size[0], image1.size[1], 3)
    I2 = numpy.array(image2.getdata()).reshape(image2.size[0], image2.size[1], 3)
    I1 = numpy.reshape(I1, width * height * 3)
    I2 = numpy.reshape(I2, width * height * 3)
    I1 = I1.astype(float)
    I2 = I2.astype(float)
    mse = numpy.mean((I1 - I2) ** 2)
    if (mse == 0):  # MSE is zero means no noise is present in the signal .
        psnr=100.0
    else:
        max_pixel = 255.0
        psnr = 20 * math.log10(max_pixel / math.sqrt(mse))
    #print("PSNR = %5.2f dB" % psnr)
    return psnr

#Compute PSNR between two vectors
def PSNR(y_true, y_pred):
    max_pixel = 1.0
    return 10.0 * (1.0 / math.log(10)) * K.log((max_pixel ** 2) / (K.mean(K.square(y_pred - y_true))))

#reads all images from folder and puts them into x array
def LoadImagesFromFolder (foldername):
    dir_list = sorted(os.listdir(foldername))

    N = 0
    Nmax = 0
    for name in dir_list:
        fullname = foldername + name
        filetype = imghdr.what(fullname)
        if filetype is None:
            print('')
        else:
            Nmax = Nmax + 1

    x = numpy.zeros([Nmax, w, h, 3])
    N = 0
    for name in dir_list:
        fullname = foldername + name
        filetype = imghdr.what(fullname)
        if filetype is None:
            print('Unknown image format for file: ', name)
        else:
            print('Progress: N = %i' % N)
            image = Image.open(fullname)
            I1 = numpy.array(image.getdata()).reshape(image.size[0], image.size[1], 3)
            x[N, :, :, :] = I1
            N = N + 1
    return x

#Model training function
def ImageCodecModel(trainfolder,trainwithnoise):
    input = layers.Input(shape=(w, h, 3))
    # Encoder
    e1 = layers.Conv2D(n1M1, (7, 7), activation="relu", padding="same")(input)
    e1 = layers.AveragePooling2D((2, 2), padding="same")(e1)
    e2 = layers.Conv2D(n2M1, (5, 5), activation="relu", padding="same")(e1)
    e2 = layers.AveragePooling2D((2, 2), padding="same")(e2)
    e3 = layers.Conv2D(n3M1, (3, 3), activation="relu", padding="same")(e2)
    e3 = layers.AveragePooling2D((2, 2), padding="same")(e3)
        # !!! масштаб шума был не очень привязан к реальному шагу квантования !!! 
    e3 = layers.BatchNormalization()(e3)

    if trainwithnoise == 1:
        # максимум по модулю для каждого объекта в батче (keepdims=True, чтобы размер совпал с e3)
        maxt = keras.ops.max(keras.ops.abs(e3), axis=[1, 2, 3], keepdims=True)
        # шаг квантования в нормализованной шкале: Δ = maxt / 2^b
        delta = maxt / (2.0 ** b)

        # ШУМ: размер известен заранее по каналам: (1, 1, 1, n3M1)
        # он растянется по batch и по пространству сам
        noise = keras.random.uniform(
            shape=(1, 1, 1, n3M1),
            minval=-0.5,
            maxval=0.5,
        )

        # итоговый шум: в интервале [-Δ/2, +Δ/2]
        e3 = e3 + delta * noise



    # Decoder
    x = layers.Conv2DTranspose(n3M1, (3, 3), strides=2, activation="relu", padding="same")(e3)
    x = layers.Conv2DTranspose(n2M1, (5, 5), strides=2, activation="relu", padding="same")(x)
    x = layers.Conv2DTranspose(n1M1, (7, 7), strides=2, activation="relu", padding="same")(x)
    x = layers.Conv2D(3, (3, 3), activation="sigmoid", padding="same")(x)

    # Autoencoder
    encoder = Model(input, e3)
    decoder = Model(e3, x)
    autoencoder = Model(input, x)
    autoencoder.compile(optimizer="adam", loss='mean_squared_error')
    autoencoder.summary()

    if LoadModel == 0:
        print("Num GPUs Available: ", len(tensorflow.config.list_physical_devices('GPU')))
        xtrain = LoadImagesFromFolder(trainfolder)
        print("xtrain shape:", xtrain.shape)

        xtrain = xtrain / 255

        with tensorflow.device('gpu'):    
            autoencoder.fit(xtrain, xtrain, epochs=epochs, batch_size=batch_sizeM1,shuffle=True)
        
        if trainwithnoise==1:
            encoder.save('encoder2.keras')
            decoder.save('decoder2.keras')
        else:
            encoder.save('encoder.keras')
            decoder.save('decoder.keras')
    else:
        if trainwithnoise==1:
            encoder = keras.models.load_model('encoder2.keras',safe_mode=False)
            decoder = keras.models.load_model('decoder2.keras',safe_mode=False)
        else:
            encoder = keras.models.load_model('encoder.keras',safe_mode=False)
            decoder = keras.models.load_model('decoder.keras',safe_mode=False)
    return encoder,decoder


#Compresses input layer by multi-alphabet arithmetic coding using memoryless source model
def EntropyEncoder (filename,enclayers,size_z,size_h,size_w):
    temp = numpy.zeros((size_z, size_h, size_w), numpy.uint8, 'C')
    for z in range(size_z):
        for h in range(size_h):
            for w in range(size_w):
                temp[z][h][w] = enclayers[z][h][w]
    maxbinsize = (size_h * size_w * size_z)
    bitstream = numpy.zeros(maxbinsize, numpy.uint8, 'C')
    StreamSize = numpy.zeros(1, numpy.int32, 'C')
    HiddenLayersEncoder(temp, size_w, size_h, size_z, bitstream, StreamSize)
    name = filename
    path = './'
    fp = open(os.path.join(path, name), 'wb')
    out = bitstream[0:StreamSize[0]]
    out.astype('uint8').tofile(fp)
    fp.close()

#Decompresses input layer by multi-alphabet arithmetic coding using memoryless source model
def EntropyDecoder (filename,size_z,size_h,size_w):
    fp = open(filename, 'rb')
    bitstream = fp.read()
    fp.close()
    bitstream = numpy.frombuffer(bitstream, dtype=numpy.uint8)
    declayers = numpy.zeros((size_z, size_h, size_w), numpy.uint8, 'C')
    FrameOffset = numpy.zeros(1, numpy.int32, 'C')
    FrameOffset[0] = 0
    HiddenLayersDecoder(declayers, size_w, size_h, size_z, bitstream, FrameOffset)
    return declayers

#This function is searching for the JPEG quality factor (QF)
#which provides neares compression to TargetBPP
def JPEGRDSingleImage(X,TargetBPP,i):
    X = X*255
    image = Image.fromarray(X.astype('uint8'), 'RGB')
    width, height = image. size
    realbpp = 0
    realpsnr = 0
    realQ = 0
    for Q in range(101):
        image.save('test.jpeg', "JPEG", quality=Q)
        image_dec = Image.open('test.jpeg')
        bytesize = os.path.getsize('test.jpeg')
        bpp = bytesize*8/(width*height)
        psnr = PSNR_RGB(image, image_dec)
        if abs(realbpp-TargetBPP)>abs(bpp-TargetBPP):
            realbpp=bpp
            realpsnr=psnr
            realQ = Q
    image.save('test.jpeg', "JPEG", quality=realQ)
    image_dec = Image.open('test.jpeg')
    I1 = numpy.array(image.getdata()).reshape(image.size[0], image.size[1], 3)
    I2 = numpy.array(image_dec.getdata()).reshape(image_dec.size[0], image_dec.size[1], 3)

    #print('\n\n Size = ',numpy.shape(I1))
    psnr = ssim(I1[ :, :, 0], I2[ :, :, 0],data_range=255.0)
    psnr = psnr + ssim(I1[ :, :, 1], I2[ :, :, 1],data_range=255.0)
    psnr = psnr + ssim(I1[ :, :, 2], I2[ :, :, 2],data_range=255.0)
    realpsnr=psnr/3.0
    JPEGfilename = 'image%i.jpeg' % i
    image.save(JPEGfilename, "JPEG", quality=realQ)
    return realQ, realbpp, realpsnr

from sklearn.cluster import MiniBatchKMeans
def TrainVQCodebook(encoder):
    """
    Обучаем кодбук векторного квантования по латентам e3 из train-папки.
    encoder: модель, которая выдаёт латент 16x16x16.
    Кодбук кладём в глобальную переменную VQ_CODEBOOK.
    """
    global VQ_CODEBOOK

    print("=== Обучение VQ кодбука по ./train ===")
    xtrain = LoadImagesFromFolder(trainfolder)
    xtrain = xtrain / 255.0

    # Прогоняем train через encoder
    latents = encoder.predict(xtrain, batch_size=batch_sizeM1)
    # Ожидаем форму (N, 16, 16, n3M1)
    N, H, W, C = latents.shape
    assert H == 16 and W == 16 and C == n3M1

    latents_flat = latents.reshape(-1, C)  # (N*H*W, C)
    print("Latents for VQ:", latents_flat.shape)
    print("Codebook size:", VQ_K)

    kmeans = MiniBatchKMeans(
        n_clusters=VQ_K,
        batch_size=1024,
        verbose=1,
        compute_labels=False,
        n_init=5,
    )
    kmeans.fit(latents_flat)

    VQ_CODEBOOK = kmeans.cluster_centers_.astype(numpy.float32)
    print("VQ кодбук обучен и сохранён в памяти (VQ_CODEBOOK.shape =", VQ_CODEBOOK.shape, ")")
    




# Исправленный 
def NeuralCompressorVQ(enc, dec):

    # Используем уже обученный глобальный кодбук
    global VQ_CODEBOOK

    # Если кодбук не обучен — дальше работать нельзя
    assert VQ_CODEBOOK is not None, \
        "Сначала нужно вызвать TrainVQCodebook(encoder2), чтобы обучить VQ_CODEBOOK"


    # VQ_K — число кодовых слов,
    # C — размерность латентного вектора 
    codebook = VQ_CODEBOOK
    Kc, C = codebook.shape  # Kc = VQ_K, C = число каналов латента

    # тест через энкодер
    encoded_layers = enc.predict(xtest, batch_size=NumImagesToShow)

    # Сохраняем размеры для удобства
    N, H, W, C = encoded_layers.shape

    # Предвычисляем квадраты норм кодовых слов:
    # codebook_sq[k] = ||e_k||^2
    codebook_sq = numpy.sum(codebook ** 2, axis=1)  # форма (VQ_K,)


    # indices_all[i, h, w] — индекс ближайшего кодового слова
    indices_all = numpy.zeros((N, H, W), dtype=numpy.uint8)


    for i in range(N):
        # латент превращаем в список векторов: (H*W, C)
        v = encoded_layers[i].reshape(-1, C)

        # ||x||^2
        v_sq = numpy.sum(v ** 2, axis=1, keepdims=True)  # форма (H*W, 1)

        # Вычисляем матрицу квадратов расстояний:
        # ||x - e||^2 = ||x||^2 + ||e||^2 - 2 * x^T e
        distances = (
            v_sq
            + codebook_sq[None, :]
            - 2.0 * v.dot(codebook.T)
        )  # форма (H*W, VQ_K)

        # V лат. вект. - ближайшее кодовое слово
        idx = numpy.argmin(distances, axis=1).astype(numpy.uint8)

        # Возвращаем индексы в пространственную форму
        indices_all[i] = idx.reshape(H, W)

    bpp = numpy.zeros(N, numpy.float16, 'C')
    decoded_indices = numpy.zeros_like(indices_all, dtype=numpy.uint8)

    for i in range(N):
        # Имя в битстриме
        binfilename = f"image_vq{i}.bin"

        # EntropyEncoder ожидает массив формы (Z, H, W)
        layer_to_encode = indices_all[i][numpy.newaxis, :, :]  # тут у меня один канал индексов 

        # Просто арифметическое кодирование 
        EntropyEncoder(binfilename, layer_to_encode, 1, H, W)

        # Считаем битрейт
        bytesize = os.path.getsize(binfilename)
        bpp[i] = bytesize * 8.0 / (w * h)

        # Декодируем индексы обратно
        dec_layer = EntropyDecoder(binfilename, 1, H, W)

        # Возвращаю размерность для индекса 
        decoded_indices[i] = dec_layer[0]

    # Здесь восстановленный латент после VQ
    encoded_layers_quantized = numpy.zeros((N, H, W, C), dtype=numpy.float32)

    for i in range(N):
        # Превращаем карту индексов (H, W) в вектор длины!!!!
        idx = decoded_indices[i].reshape(-1)

        # codebook[idx]  делаем обратно в вектор (H*W, C)
        encoded_layers_quantized[i] = codebook[idx].reshape(H, W, C)

    # Референс 
    decoded_imgs_ref = dec.predict(encoded_layers, batch_size=NumImagesToShow)

    # Итоги после векторного квантования и арифметического кодирования
    decoded_imgs_vq = dec.predict(encoded_layers_quantized, batch_size=NumImagesToShow)

    return bpp, decoded_imgs_ref, decoded_imgs_vq



# СКАЛЯРНОЕ КВАНТОВАНИЕ  
def NeuralCompressor(enc,dec):
    # Прогоняем тестовые изображения через энкодер, чтобы получить сжатое представление
    encoded_layers = enc.predict(xtest, batch_size=NumImagesToShow)
    
    # Массив для хранения максимальных значений каждого изображения (нужно для денормализации)
    max_encoded_layers = numpy.zeros(NumImagesToShow, numpy.float16, 'C')

    # --- 2. НОРМАЛИЗАЦИЯ ---
    for i in range(NumImagesToShow):
        # Находим максимальное абсолютное значение в текущем слое
        max_encoded_layers[i] = numpy.max(numpy.abs(encoded_layers[i]))
        
        # Делим весь слой на этот максимум, чтобы значения были в диапазоне [-1, 1]
        encoded_layers[i] = encoded_layers[i] / max_encoded_layers[i]
 


    #Quantization of layer to b bits
    encoded_layers1 = numpy.clip(encoded_layers, 0, 0.9999999)
    encoded_layers1 = K.cast(encoded_layers1*pow(2, b), "int32")

 
    bpp = numpy.zeros(NumImagesToShow, numpy.float16, 'C') # Сюда пишем размер (бит на пиксель)
    declayers = numpy.zeros((NumImagesToShow, 16, 16, 16), numpy.uint8, 'C') # Сюда вернем данные после декодера

    for i in range(NumImagesToShow):
        binfilename = 'image%i.bin' % i
        
        # Сжимаем квантованные признаки арифметическим кодированием и сохраняем в файл .bin
        EntropyEncoder(binfilename, encoded_layers1[i], 16, 16, 16)
        
        # Считаем размер получившегося файла в битах и делим на кол-во пикселей (bpp)
        bytesize = os.path.getsize(binfilename)
        bpp[i] = bytesize * 8 / (w * h)
        
        # Сразу читаем файл обратно (имитируем процесс передачи и получения данных)
        declayers[i] = EntropyDecoder(binfilename, 16, 16, 16)

    # --- 5. ОБРАТНОЕ КВАНТОВАНИЕ (DEQUANTIZATION) ---
    print(bpp)
    # Смещение на половину шага квантования для минимизации ошибки восстановления
    shift = 1.0 / pow(2, b + 1)
    
    # Преобразуем целые индексы обратно в дробные числа [0.0, 1.0]
    declayers = (K.cast(declayers, "float32") + 0.5) / pow(2, b)

    # Добавляем смещение, чтобы попасть в середину интервала квантования
    declayers = declayers + shift

    # --- 6. ДЕНОРМАЛИЗАЦИЯ И РЕКОНСТРУКЦИЯ ---
    encoded_layers_quantized = numpy.zeros((NumImagesToShow, 16, 16, 16), numpy.double, 'C')
    for i in range(NumImagesToShow):
        # Восстанавливаем оригинальный масштаб признаков, умножая на сохраненный максимум
        encoded_layers_quantized[i] = K.cast(declayers[i] * max_encoded_layers[i], "float32")
        # Для сравнения сохраняем и неквантованные признаки в том же масштабе
        encoded_layers[i] = K.cast(encoded_layers[i] * max_encoded_layers[i], "float32")
    
    # Восстанавливаем изображения через декодер из чистых признаков
    decoded_imgs = dec.predict(encoded_layers, batch_size=NumImagesToShow)
    # Восстанавливаем изображения из квантованных признаков (те, что прошли через файл .bin)
    decoded_imgsQ = dec.predict(encoded_layers_quantized, batch_size=NumImagesToShow)
    
    return bpp, decoded_imgs, decoded_imgsQ


"""
    # --- 3. КВАНТОВАНИЕ ---
    # Обрезаем значения меньше 0 и больше 0.999... (оставляем только положительную часть [0, 1))
    encoded_layers1 = numpy.clip(encoded_layers, 0, 0.9999999)
    
    # Масштабируем до b бит (например, если b=2, то умножаем на 4)
    # +0.5 обеспечивает корректное округление к ближайшему целому (round)
    encoded_layers1 = K.cast(encoded_layers1 * pow(2, b) + 0.5, "int32")

    # --- 4. ЭНТРОПИЙНОЕ КОДИРОВАНИЕ ---
    
"""  

# Main function
if __name__ == '__main__':
    #Load test images
    xtest = LoadImagesFromFolder(testfolder)
    xtest = xtest / 255

    #Train/load the model
    encoder, decoder = ImageCodecModel(trainfolder,0)
    encoder2, decoder2 = ImageCodecModel(trainfolder,1)
    
    bpp, decoded_imgs, decoded_imgsQ = NeuralCompressor(encoder,decoder)  
    bpp2, decoded_imgs2, decoded_imgsQ2 = NeuralCompressor(encoder2,decoder2)    

        # Обучаем кодбук по ./train на втором автоэнкодере (с noise)
    TrainVQCodebook(encoder2)

    # Векторное квантование + ААК
    bpp_vq, decoded_imgs_ref_vq, decoded_imgsQ_vq = NeuralCompressorVQ(encoder2, decoder2)

       #Shows NumImagesToShow images from the test set
    #For each image the following results are presented
    #Raw image (RAW)
    #Image, represented by the model (without noise additing during training) - AE1
    #Image, represented by the model (with noise additing during training) - AE2
    #Image after vector quantization (VQ-AE)
    #Corresponding JPEG image at the same compression level
    #Q is the quality metric measured as SSIM
    #bpp is bit per pixel after compression (bpp for RAW data is 24 bpp)

    # 1-я строка: RAW
    for i in range(NumImagesToShow):
        title = ''
        plt.subplot(5, NumImagesToShow, i + 1).set_title(title, fontsize=10)
        if i == 0:
            plt.subplot(5, NumImagesToShow, i + 1).text(-50, 64, 'RAW')
        plt.imshow(xtest[i, :, :, :], interpolation='nearest')
        plt.axis(False)

    # 2-я строка: AE1 (скалярное квантование, без шума при обучении)
    for i in range(NumImagesToShow):
        psnr = ssim(xtest[i, :, :, 0], decoded_imgsQ[i, :, :, 0], data_range=1.0)
        psnr += ssim(xtest[i, :, :, 1], decoded_imgsQ[i, :, :, 1], data_range=1.0)
        psnr += ssim(xtest[i, :, :, 2], decoded_imgsQ[i, :, :, 2], data_range=1.0)
        psnr /= 3.0

        title = 'Q=%2.2f bpp=%2.2f' % (psnr, bpp[i])
        plt.subplot(5, NumImagesToShow, NumImagesToShow + i + 1).set_title(title, fontsize=10)
        if i == 0:
            plt.subplot(5, NumImagesToShow, NumImagesToShow + i + 1).text(-50, 64, 'AE1')
        plt.imshow(decoded_imgsQ[i, :, :, :], interpolation='nearest')
        plt.axis(False)

    # 3-я строка: AE2 (скалярное квантование, автоэнкодер обучен с шумом)
    for i in range(NumImagesToShow):
        psnr = ssim(xtest[i, :, :, 0], decoded_imgsQ2[i, :, :, 0], data_range=1.0)
        psnr += ssim(xtest[i, :, :, 1], decoded_imgsQ2[i, :, :, 1], data_range=1.0)
        psnr += ssim(xtest[i, :, :, 2], decoded_imgsQ2[i, :, :, 2], data_range=1.0)
        psnr /= 3.0

        title = 'Q=%2.2f bpp=%2.2f' % (psnr, bpp2[i])
        plt.subplot(5, NumImagesToShow, 2 * NumImagesToShow + i + 1).set_title(title, fontsize=10)
        if i == 0:
            plt.subplot(5, NumImagesToShow, 2 * NumImagesToShow + i + 1).text(-50, 64, 'AE2')
        plt.imshow(decoded_imgsQ2[i, :, :, :], interpolation='nearest')
        plt.axis(False)

    # 4-я строка: VQ-AE (векторное квантование + арифметический кодер)
    for i in range(NumImagesToShow):
        psnr = ssim(xtest[i, :, :, 0], decoded_imgsQ_vq[i, :, :, 0], data_range=1.0)
        psnr += ssim(xtest[i, :, :, 1], decoded_imgsQ_vq[i, :, :, 1], data_range=1.0)
        psnr += ssim(xtest[i, :, :, 2], decoded_imgsQ_vq[i, :, :, 2], data_range=1.0)
        psnr /= 3.0

        title = 'Q=%2.2f bpp=%2.2f' % (psnr, bpp_vq[i])
        plt.subplot(5, NumImagesToShow, 3 * NumImagesToShow + i + 1).set_title(title, fontsize=10)
        if i == 0:
            plt.subplot(5, NumImagesToShow, 3 * NumImagesToShow + i + 1).text(-50, 64, 'VQ-AE')
        plt.imshow(decoded_imgsQ_vq[i, :, :, :], interpolation='nearest')
        plt.axis(False)

    # 5-я строка: JPEG 
    for i in range(NumImagesToShow):
        JPEGQP, JPEGrealbpp, JPEGrealpsnr = JPEGRDSingleImage(xtest[i, :, :, :], bpp[i], i)
        JPEGfilename = 'image%i.jpeg' % i
        JPEGimage = Image.open(JPEGfilename)

        title = 'Q=%2.2f bpp=%2.2f' % (JPEGrealpsnr, JPEGrealbpp)
        plt.subplot(5, NumImagesToShow, 4 * NumImagesToShow + i + 1).set_title(title, fontsize=10)
        if i == 0:
            plt.subplot(5, NumImagesToShow, 4 * NumImagesToShow + i + 1).text(-50, 64, 'JPEG')
        plt.imshow(JPEGimage, interpolation='nearest')
        plt.axis(False)

    plt.show()
    input("Нажми Enter, чтобы закрыть окно...")

