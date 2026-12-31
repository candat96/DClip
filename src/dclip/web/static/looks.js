// Hai kiểu dựng của video (khớp với looks.py). Video cũ chưa ghi kiểu là Ảnh nổi.
export const NEW_LOOK = "ghi-chu-ben";
export const LOOKS = {
  "ghi-chu-ben": { name: "Ghi chú bên (mới)", help: "Clip đứng một bên, bên kia là 1–3 ý tóm tắt điều người đó nói, từ khoá gạch chân. Thẻ chữ nền sáng, con số lớn. Không có ảnh, icon." },
  "anh-noi": { name: "Ảnh nổi (như cũ)", help: "Clip ở giữa, ảnh và con số nổi lên bên cạnh khi người đó nói tới. Thẻ chữ nền tối, thẻ bài báo." },
};
export const lookOf = (video) => (LOOKS[video?.look] ? video.look : "anh-noi");
