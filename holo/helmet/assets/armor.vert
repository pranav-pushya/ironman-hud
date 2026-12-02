#version 130
uniform mat4 p3d_ModelViewProjectionMatrix;
uniform mat4 p3d_ModelViewMatrix;
uniform mat3 p3d_NormalMatrix;
in vec4 p3d_Vertex;
in vec3 p3d_Normal;
in vec4 p3d_MultiTexCoord0;
out vec3 eyePos;
out vec3 eyeNormal;
out vec3 localPos;
out vec2 metalUV;
void main() {
    gl_Position = p3d_ModelViewProjectionMatrix * p3d_Vertex;
    eyePos = (p3d_ModelViewMatrix * p3d_Vertex).xyz;
    eyeNormal = p3d_NormalMatrix * p3d_Normal;
    localPos = p3d_Vertex.xyz;
    metalUV = p3d_MultiTexCoord0.xy;
}
