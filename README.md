# Telegram davet ve key botu

## Özellikler
- `/start`: zorunlu kanal üyeliğini kontrol eder.
- Üye değilse kanal bağlantısı ve “Katıldım, kontrol et” düğmesi gösterir.
- Üyeyse “Key al” ve “Davet linkim” menülerini gösterir.
- Her kullanıcıya `https://t.me/BOT_USERNAME?start=ref_USER_ID` kişisel linki verir.
- Davet edilen kişi linkten botu başlatıp zorunlu kanallara katılınca tekil davet olarak sayılır.
- 10 geçerli davette 1 saatlik key verir. `INVITES_REQUIRED` ve `KEY_SECONDS` değiştirilebilir.

## Kurulum
1. BotFather'dan token al. Tokeni kimseyle paylaşma ve GitHub'a koyma.
2. Upstash Redis oluşturup REST URL ve token al.
3. Bu klasörü GitHub'a yükle ve Vercel'de deploy et.
4. Vercel > Project Settings > Environment Variables bölümüne `.env.example` içindeki değerleri ekle.
5. `REQUIRED_CHANNELS` değerini `KANAL_ID=GERCEK_KATILIM_URL` biçiminde ayarla. Birden fazla kanal virgülle ayrılır.
6. Botu zorunlu kanalda yönetici yap; üyelik kontrolü için gereklidir.
7. Deploy sonrası webhook'u ayarla:
   `https://api.telegram.org/bot<TOKEN>/setWebhook?url=https://<VERCEL-DOMAIN>/api/webhook`

## Önemli notlar
- Linke tıklamak tek başına davet sayılmaz. Kişi botu başlatmalı ve zorunlu kanallara katılmalıdır.
- Bu örnek key'i Redis'te süreli saklar. Mevcut uygulamanın key'i kabul etmesi için ayrıca uygulama tarafında güvenli bir doğrulama endpoint'i gerekir.
- `BOT_TOKEN`, `KV_TOKEN` ve `WEBHOOK_SECRET` gizli tutulmalıdır.
- Vercel adresi `/api/webhook` şeklindedir; ayrıca `/webhook` rewrite gerekmiyor.
